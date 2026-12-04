# § 9. Ses partages

Ce que tu partages (tes boîtes, tes comptes Teams, tes services, tes agendas, tes entrées du coffre, tes machines), avec
qui et à quel niveau ; ce qu'on te partage. Le code fait foi dans `app/me/sharing.py`, et pour chaque sorte dans le `sharing.py` de son domaine ; ce
que le moteur en fait : `docs/moteur/api-moi.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/people` | les personnes à qui partager |
| `GET /api/moi/shares` | ce que tu partages, et ce qu'on te partage |
| `POST /api/moi/shares/set` | partager à un niveau, ou retirer un partage |

## Les règles à ne pas casser (ADR 0188, 0210)

- **Seul le propriétaire partage**, et seulement avec une personne qui a un compte. Décider des brouillons d'une
  ressource, la régler (sa règle d'envoi comprise, § 7) et la repartager restent au propriétaire : un partage n'y
  suffit pas (403).
- Un opérateur voit tous les partages dans la console (Réglages › Droits › Partages) et peut y retirer celui d'une
  boîte, d'un compte Teams ou d'un agenda : la même écriture, qui disparaît de `given` et de `received` comme si son
  propriétaire l'avait retiré. Il n'en donne aucun.

## Ce qu'ouvre un niveau

- Une boîte ou un compte Teams partagé paraît chez la personne avec son niveau (`level`) et le nom de son propriétaire
  (`owner_name`), dans `GET …/mail/boxes` et `GET …/teams/accounts`.
- `lire` : lire. `preparer` : aussi « Préremplir avec Mika » ; ses brouillons attendent l'accord du propriétaire, quoi
  que dise la règle d'envoi de la ressource. `servir` : écrire, répondre, ranger, comme le propriétaire.
- Un service partagé reçoit une ligne d'accès pour la personne : `lire`, ses outils qui lisent ; `servir`, aussi ceux
  qui agissent, sur sa demande à elle. `preparer` n'a pas de sens pour un service : 400. Elle le lit dans
  `GET …/mcp/services` (`received`, § 8), sans son adresse ni ses en-têtes.
- Un agenda partagé (ADR 0309) paraît dans ses agendas (`…/agenda/calendars`, `level`), à ce qu'il ouvre (§ 13).
- Une entrée du coffre, ou une catégorie entière (ADR 0329), se partage à ses niveaux : `utiliser` (révéler, copier, le
  code 2FA), `modifier` (en plus, changer la valeur) ; elle paraît dans « Partagées avec moi » (§ 16). Sa base les
  tient : un opérateur les voit dans Réglages › Droits › Partages et les retire sur la fiche de l'entrée.
- Une machine du bastion (ADR 0331) se partage à ses niveaux : `connecter` (s'y connecter sans voir aucun secret),
  `administrer` (en plus, la régler) ; elle paraît dans ses Serveurs (§ 17), où elle se partage d'habitude (fiche ›
  Accès, borné à un compte au besoin : un changement de niveau le garde). Sa base les tient, comme le coffre.

## Les routes

- **`GET people`** → `{"items"}` : chaque compte actif sauf toi — `person`, `name`, `owner` (une de ses
  propriétaires, à qui ce qui est « à toi » est déjà).
- **`GET shares`** → `given` (ce que tu partages : `kind`, `key`, `title`, `person`, `name`, `level`) et `received` (ce
  qu'on te partage : `kind`, `key`, `title`, `level`, `owner_name`). Chacun dit aussi `level_label` (son niveau en
  mots) et `levels` (ceux que sa sorte permet, `{code, label}` : un service sans `preparer`, le coffre `utiliser` et
  `modifier`, une machine `connecter` et `administrer`) — ce qu'un écran propose pour le changer.
- **`shares/set`** : `kind` (`mail`, `teams`, `mcp`, `agenda`, `coffre`, `serveurs` ; pour un agenda, `key` est sa
  clé ; pour le coffre, `entree:<n>` ou `categorie:<n>` ; pour une machine, `machine:<n>`), `key`, `person`, `level`
  (`lire`, `preparer`, `servir` ; pour le coffre, `utiliser`, `modifier` ; pour une machine, `connecter`,
  `administrer` ; vide : retirer).
- Partager va à une personne qui a un compte actif (400 sinon) ; retirer vaut aussi pour un compte fermé depuis.
  Toi-même : 400, pour partager comme pour retirer. Une ressource « à toi » à une de ses propriétaires : 400 (elle
  est déjà à elle). Une ressource qu'on te partage (un service aussi) : 403 ; ni à toi ni partagée : 404.
