# § 17. Serveurs

Tes machines et celles qu'on te partage (ADR 0331–0334) : leurs comptes, leur clé d'hôte, les commandes sensibles, les
procédures, les sessions et leurs écrans, les demandes d'accord de Mika ; le terminal web. Le code fait foi dans
`app/domains/bastion/api/` (`read.py`, `write.py`, `procedures.py`, `terminal.py`, `strand.py`) et `app/domains/bastion/reach.py`
(ce que tu as d'une machine, ce que tu peux en faire). Le terminal, ses trames : `docs/protocole-moi/serveurs/terminal.md`.
Tes relais (`…/serveurs/relais`, ADR 0392) : `docs/protocole-moi/serveurs/relais.md`.
Ce que Mika y fait (ses outils, ses cartes, ses procédures) : `docs/moteur/plugins/bastion.md` ; ses mains, le
registre des sessions : `docs/moteur/bastion.md`. Les clés SSH sont des entrées du coffre (§ 16, `cles-ssh/…`).

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/serveurs` | tes machines, celles qu'on te partage, « À voir », tes sessions ouvertes |
| `GET /api/moi/serveurs/machines/<n>` | la fiche d'une machine |
| `POST /api/moi/serveurs/machines/creer` | déclarer une machine |
| `POST …/machines/<n>/modifier`, `…/niveau`, `…/supprimer` | ce qui la décrit, le niveau de Mika, la supprimer |
| `POST …/machines/<n>/comptes/creer`, `…/comptes/<a>/modifier`, `…/comptes/<a>/supprimer` | ses comptes |
| `POST …/machines/<n>/cle-hote/confirmer`, `…/cle-hote/oublier` | sa clé d'hôte |
| `POST …/machines/<n>/sensibles/ajouter`, `…/sensibles/retirer`, `…/sensibles/<r>/supprimer` | ses commandes sensibles |
| `POST …/machines/<n>/partager`, `…/partages/<s>/retirer` | ses partages |
| `POST …/machines/<n>/fil` | lier un fil de travail du mode pro à la machine (ADR 0343) |
| `POST /api/moi/serveurs/partages/<s>/quitter` | « Ne plus la recevoir » |
| `POST …/machines/<n>/procedures/creer`, `…/procedures/<p>/modifier`, `…/supprimer` | écrire ses procédures |
| `GET /api/moi/serveurs/procedures/<p>` | une procédure et ses derniers lancements |
| `POST /api/moi/serveurs/procedures/<p>/valider`, `…/heure`, `…/retirer`, `…/lancer` | les décisions de son propriétaire |
| `GET /api/moi/serveurs/accords` | les demandes de Mika qui attendent |
| `POST /api/moi/serveurs/accords/<id>/decider` | Accorder, « Accorder 30 min », Refuser |
| `GET /api/moi/serveurs/sessions`, `…/machines/<n>/sessions` | tes sessions et celles de tes machines ; celles d'une machine |
| `GET /api/moi/serveurs/sessions/<s>`, `…/sessions/<s>/ecran` | une session et ses commandes ; son écran enregistré |
| `POST /api/moi/serveurs/sessions/<s>/fermer` | fermer une session ouverte |
| `GET /api/moi/serveurs/commandes?q=` | chercher dans les commandes |
| `GET /api/moi/serveurs/reglages` | la liste de départ des commandes sensibles, la garde, le réseau local, tes clés SSH |
| WebSocket `/api/moi/serveurs/terminal` | le terminal : une session SSH par connexion |

## Les règles à ne pas casser

- **Aucun secret.** Un compte nomme son entrée du coffre (`entry` : son numéro ; son nom et sa sorte seulement si tu la
  vois), jamais sa valeur. Une commande, sa sortie et un écran sont rangés masqués. Le serveur s'authentifie seul au
  moment de se connecter ; Injecter (le terminal) tape la valeur côté serveur.
- **À qui** (ADR 0331). Une machine est à son propriétaire (`access` : `proprietaire`). Un partage donne `connecter`
  (le terminal avec ses comptes — tous, ou le seul que nomme le partage —, ses propres sessions) ou `administrer` (en
  plus : son nom, ce qui la décrit, ses comptes, écrire ses procédures). Une machine ni à toi ni partagée : 404,
  même pour un opérateur.
- **Au propriétaire seulement** (403 pour un partage) : son adresse, son port et ses routes, sa clé d'hôte (la
  confirmer, l'oublier), « réservé aux personnes » sur un compte, le niveau de Mika, les commandes sensibles, les
  partages, supprimer, valider une procédure, lui donner son heure ou la retirer, décider d'une demande de Mika,
  relire toutes les sessions de la machine, fermer celle d'une autre personne. `can` dit ce que tu peux faire
  (`address`, `host_key`, `people_only`…) ; la route le refuse aussi. Une valeur renvoyée telle qu'elle est passe.
- **Qui relit quoi** (ADR 0334) : le propriétaire, toutes les sessions de sa machine ; chacun, les siennes et celles que
  Mika a ouvertes pour lui. Administrer ne donne pas les sessions des autres. La recherche porte sur les commandes,
  jamais sur le texte des écrans.
- **Les secrets du propriétaire ne partent que vers l'hôte qu'il a confirmé** (ADR 0331) : sa clé d'hôte se confirme
  par lui, sur l'empreinte vue (une autre : 400). Une autre adresse ou un autre port remettent ses clés d'hôte à
  confirmer et referment son ouverture au réseau local.
- **Le réseau local** (ADR 0331), selon le réglage du serveur (`reglages` → `local`) : réservé aux opérateurs (un
  opérateur, la machine d'un opérateur, une machine qu'un opérateur a ouverte : `local` de la machine), ouvert à tous
  les comptes (les adresses privées, jamais le serveur lui-même), ou fermé à tous. Le terminal le refuse sinon
  (`route`).
- **Les numéros** (`<n>`, `<a>`, `<s>`, `<p>`) sont ceux de la base ; les instants, en ms. Une création redite avec la
  même clé d'envoi ne refait rien. Un refus de la base (un nom vide, un hôte illisible, une clé prise) : 400 en mots.

## Lire

- **`GET serveurs`** → `machines` (une par machine : `id`, `key`, `name`, `host`, `port`, `purpose`, `tags`, `routes` —
  `{route, kind, label, via}`, `via` : la machine du rebond, ou le relais et s'il est branché (`connected`) —, `level` et `level_label` — ce que Mika peut y faire —,
  `owner`, `mine`, `access` et `access_label`, `can`, `local` — `{open, by, at}` —, `host_key` — la clé qui compte : à
  confirmer d'abord —, `accounts` (leur nombre), `open_sessions`, `open_by` et `opened` (`session`, `who`, `user`,
  `since`, `mika_cut`), `last_session` (la dernière fermée), `procedures`, `to_validate`, `procedure_items` (`id`,
  `name`, `state`, `daily_at`, `proposed_by`), `accords`, `shares` (à son propriétaire, ses partages nommés : `id`,
  `person`, `level`, `level_label`, `account`, `created`, `by` ; vide pour les autres), `my_share` — le partage qui te
  la donne, pour « Ne plus la recevoir » —, `system`, `banner`, `address` (ce qu'elle a dit d'elle, plus bas)), `todo` (« À voir » : `cle_hote` au propriétaire, `procedure` proposée au propriétaire,
  `accord`), `open` (tes sessions ouvertes : `session`, `machine`, `user`, `since`, `mika_cut`), `levels`, `shares`,
  `secure` (faux : en http hors du réseau local, le terminal sera refusé).
- **Ce qu'une machine dit d'elle** (ADR 0333 : rien n'y est lancé pour le savoir) : `banner`, la bannière SSH de sa
  dernière connexion (« SSH-2.0-OpenSSH_9.2p1 Debian-2+deb12u3 ») ; `system`, ce qu'on en lit (« Debian 12 »,
  « Ubuntu 24.04 », sinon son serveur SSH : « OpenSSH 9.9 ») ; `address`, l'adresse jointe par la route serveur quand
  l'hôte est un nom. Gardés une fois sa clé d'hôte confirmée, vides avant, effacés quand l'hôte ou le port change.
- **Qui** (`owner`, `who`, `by`…) : `{kind, key, name, me}`, `kind` `mika`, `personne` ou `oubliee` ; `me` : la personne
  connectée (l'écran dit « Toi »).
- **`GET machines/<n>`** : la même forme, plus `accounts` (à qui l'administre, tous ; sinon ceux dont tu te sers :
  `id`, `user`, `people_only` — « réservé aux personnes », jamais à Mika —, `note`, `entry`, `usable`), `host_keys` (à
  qui l'administre : `id`, `algorithm`, `fingerprint`, `state` — `a_confirmer`, `confirmee`, `changee`, `remplacee` —,
  `seen`, `last_seen`, `decided_by`, `decided_at`), `sensitive` (`defaults` : la liste par défaut, `removed` si la
  machine en retire une et la `rule` qui le dit ; `added`), `procedures`, `shares` (nommés, au propriétaire), `open_sessions`,
  `jumps` et `relays` (au propriétaire, qui seul règle ses routes : les machines par où elle peut rebondir, ses relais).
- **Une procédure** : `id`, `name`, `steps`, `state` (`proposee`, `validee`), `account`, `runs_as` (le compte sur
  lequel elle partirait : le sien, sinon le premier dont Mika peut se servir), `seen` (l'empreinte de ses commandes et
  de ce compte, à renvoyer pour la valider), `proposed_by`, `validated_by`, `validated_at`, `daily_at` (minutes après
  minuit ; `null` : à la demande), `why`.
  **`procedures/<p>`** → `procedure`, `runs` (ses derniers lancements que le journal garde : `proposal`, `at`,
  `done_at`, `how` — `heure`, `lancee` par son propriétaire, `carte` sur un accord, `seule` —, `by`, `status` et
  `status_label`, `ok`, `why`, `session` — 0 si tu ne la relis pas —, `exit_status`).
- **Les sessions** (`?ouvertes=1`, `offset`, `limit` ≤ 200 → `items`, `more`) — `GET sessions` : les tiennes, celles
  que Mika a ouvertes pour toi et toutes celles de tes machines — : `id`, `machine` (`id`, `name`, `key`), `who`, `for` (pour
  qui Mika l'a ouverte), `account`, `user`, `route`, `origin` (`terminal`, `chat`, `pro`, `procedure`, `rebond`,
  `agent:<nom>` : un agent à qui ses outils sont prêtés, ADR 0394), `origin_label`,
  `via_session`, `started`, `ended`, `open`, `held` (un terminal la tient), `mika_cut`, `exits`, `screen`,
  `closed_by`, `reason`. **`sessions/<s>`** ajoute `commands` (masquées, leur sortie entière) et `can_close`.
- **`…/ecran`** (`offset`, `limit` : des événements) → `header` (`width`, `height`, `timestamp`, `title`), `events`
  (`[t, sorte, données]` : `o` ce que la machine a affiché, masqué ; `r` une taille `colsxrows` ; `m` un repère — une
  commande repérée, un rebond de Mika, une injection par son nom), `next`, `total`, `duration`, `complete`, `open`.
  Une session ouverte se relit jusqu'à ce que son écran a déjà enregistré ; un écran parti (90 jours) : 404.
- **`commandes`** (`q` : 200 caractères, `machine`, `offset`, `limit`) → `items` (`id`, `session`, `machine`,
  `machine_name`, `machine_key`, `user` (le compte), `who`, `at`, `text`, `source` — `reperee` : vue à l'écran d'un
  terminal —, `exit_status`, `duration_ms`, `output` (bornée), `output_cut`, `sensitive`, `granted_by`, `grant` —
  comment une commande de Mika a été accordée : `carte`, `procedure`, `trente` (pendant 30 min accordées),
  `confiance` (tapée dans ton shell sous « Tout accepter ») ; vide sinon —), `more`.
- **`reglages`** → `sensitive` (la liste de départ, réglée par l'opérateur dans la console : `key`, `label`, `why` ; un
  motif qu'il y a ajouté a pour clé et libellé lui-même, sans `why`), `by_machine` (chacune de tes machines qui s'en
  écarte : `machine` — `id`, `name`, `key` —, `added` — `id`, `pattern`, `why` —, `removed` — `id`, `key`, `label`,
  `why` : une de la liste de départ qui n'y vaut plus), `keep` (la garde réglée : `sessions_days`, `screens_days`),
  `footprint` (la place que prennent tes machines : `sessions`, `commands`, `screens` — les sessions qui ont un écran
  —, `screens_bytes`, `rows_bytes` — sessions et commandes —), `local` (`mode` : `operateurs`, `tous`, `ferme` ;
  `label`), `ssh_keys` (tes clés SSH du coffre : `entry`, `name`,
  `fingerprint`, `public_key`, `has_passphrase`, `created`, `used_by` : les comptes qui s'en servent), `origins`,
  `secure` (faux : en http hors du réseau local, l'écran n'envoie ni clé privée ni phrase de passe).

## Écrire

- **`machines/creer`** : `name`, `host` ; `port` (22), `key` (vide : tirée du nom), `purpose`, `tags`, `routes`
  (`serveur`, `rebond:<n>`, `relais:<n>`), `level` (`invisible` par défaut, `connait`, `accord`, `seule`) → `{"ok", "message",
  "machine"}`. **`…/modifier`** : ces champs, sauf `level` (400 : **`…/niveau`**, au propriétaire) ; `host`, `port`
  et `routes` changés par un partage : 403 → la fiche.
  **`…/supprimer`** : ses comptes, partages, sessions, écrans et procédures partent ; ses terminaux se ferment.
- **Un compte** : `entry` (une entrée du coffre à toi ou partagée avec toi, un identifiant, une clé d'API ou une clé
  SSH), `people_only` (le changer : au propriétaire), `note`. Son identifiant (`user` dans les réponses) est celui de
  l'entrée (ADR 0342) : une entrée sans identifiant est refusée (400), un `user` envoyé est ignoré, et changer
  l'identifiant dans le coffre change le compte. Un partage borné à un compte part avec lui ; une entrée ou son
  identifiant changés, ou le compte retiré, ramènent ses procédures validées à `proposee`.
- **`cle-hote/confirmer`** (au propriétaire) : `fingerprint` → `host_key` ; la confirmée d'avant devient `remplacee`.
  **`cle-hote/oublier`** : elle repasse à confirmer.
- **`sensibles/ajouter`** (`pattern`, `why`) ; **`sensibles/retirer`** (`key` : une de la liste de départ, qui ne
  vaut plus sur cette machine) ; **`sensibles/<r>/supprimer`** : un ajout retiré, une commande par défaut rendue.
- **`partager`** : `person` (qui a un compte, pas toi), `level` (`connecter`, `administrer` ; vide : retirer),
  `account` (le seul compte qu'il ouvre ; 0 : tous).
- **`sessions/<s>/fermer`** (`reason`) : la tienne, ou au propriétaire celle d'une autre personne — son terminal se
  ferme et le dit (`closed`, `by`) ; une session de Mika se ferme d'elle-même (409).
- **`machines/<n>/fil`** (`strand` : l'identifiant d'un fil du chat) → `{"strand"}` : ce fil devient celui de la
  machine pour toi (l'action `bastion.lier_fil`, `bastion.strand_bound`) ; le terminal le rend (`ready.strand`).
  Une machine absente ou pas à toi : 404 ; pas opérateur (le mode pro) : 403 `pro_only` ; un identifiant invalide
  (les règles des fils du chat) : 400 ; Mika Invisible sur la machine : 409 `invisible`.

## Procédures et accords

- **Une procédure** (`name`, `steps`, `account`, `why`) s'écrit par qui administre la machine ; écrite ou changée (une
  commande, le compte), elle est `proposee`. Son propriétaire la **`valider`** — `seen`, l'empreinte lue (400 sans ;
  changée depuis : 409, rien n'est validé) ; le compte lu s'y fige —, lui donne son heure (**`heure`** :
  `daily_at`, -1 : à la demande) ou la **`retirer`** (elle redevient proposée) : les actions de son plugin, auditées
  `moi.bastion.<action>`. **`lancer`** (validée ; Mika au moins « Sur ton accord » sur la machine, sinon 409) : son
  geste est l'accord, elle part par Mika dans une session `procedure` → `{"ok", "message", "proposal"}`, audité
  `moi.serveur_procedure` ; **`valider`** avec `lancer` : « Valider et lancer ». Les autres gestes sur une machine
  (elle, son niveau, ses comptes, sa clé d'hôte, ses commandes sensibles, ses partages, une procédure écrite, une
  session fermée) s'auditent `moi.serveur_<geste>` : qui, quelle machine, jamais une valeur.
- **`GET accords`** (`session` : celles qui passent par cette session) → `items` : `id`, `capability` et `label`,
  `op`, `machine`, `owner`, `for`, `text` (exactement ce qui partirait), `digest`, `blocked`, `via_session`, `at`,
  `expires`, `mine`, `choices` (à qui décide : `accept`, `trente` — jamais pour une commande sensible ni tapée dans
  un shell —, `refuse`) ; une commande à taper dans un shell (`op: "taper"`) dit aussi `command` (masquée par les
  secrets des comptes de la machine) et `sensitive` (les clés des règles qu'elle touche).
- **`accords/<id>/decider`** : `decision`, `seen` (le `digest` lu ; pour accepter) → `{"ok", "status"}`. Au seul
  propriétaire de la machine (403 ; Administrer ne la donne pas) — une commande à taper dans un shell (`op:
  "taper"`), à la personne dont c'est le shell (ADR 0343 ; `trente` : 400) ; une demande qui n'est ni sur ta machine
  ni pour toi : 404 ; ce qui partirait a changé ou ne peut plus partir tel quel : 409, rien ne part. La même carte
  est dans le chat.

## Le direct (§ 2 bis)

- Toute écriture du bastion (une machine, un compte, une clé d'hôte, un partage, une commande sensible, une
  procédure, une session ouverte ou fermée, une commande) part en `serveurs`, avec les machines touchées (`machines`),
  à leur propriétaire et à qui elles sont partagées ; ce que Mika y demande, y fait ou s'y voit accorder aussi. Qui en
  perd l'accès (un partage retiré, une machine supprimée) reçoit `serveurs` sans clé : il relit tout.
