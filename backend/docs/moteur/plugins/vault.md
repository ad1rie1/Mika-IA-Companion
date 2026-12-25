# Le plugin `vault` : le coffre de mots de passe

Ce que Mika fait du coffre de chacun : savoir ce qu'elle a le droit d'en connaître, faire passer une entrée ou un
code 2FA, ranger ou renouveler un mot de passe que le serveur génère, demander l'accord du propriétaire — sans
jamais voir une valeur. Le coffre lui-même (la base, les scellés, les versions, l'historique, l'import) est l'adaptateur.

| | |
|---|---|
| Plugin | `plugins/vault/` (`rights.py` : ses droits ; `tools.py` : ses outils ; `cards.py` : ses capacités, leurs cartes, l'échéance ; `initiative.py` : ce qu'elle a à faire passer ; `actions.py` : ce que décide le propriétaire ; `inspect.py` : ses vues de la console, sa sorte de droits, les gestes d'un opérateur) |
| Contrat | `contracts/vault.py` (`VaultRule`, `RIGHTS_SORT`, les capacités, `vault.passed`, `vault.stored`, les faits `vault.request` et `vault.untold`, `CARD_REASON`, les notes, `link_request`, `use_request`) |
| Port | `ports/vault.py` (`VaultPort`, `effective_level`, `host_matches`) |
| Adaptateur | `adapters/vault/` (la base `vault`, `store.py`, `config.py` : ses réglages d'exploitation) |
| Domaine | `app/domains/vault/` (réglages, câblage et entretien ; `port.py` : les bulles du chat, qui accepte une demande, « Partager durablement » depuis la carte ; l'API par personne, ses partages, sa console : `console/`, son aperçu : `preview.py`) |
| Console | `docs/console/outils.md` (§ Coffres) |
| Protocole | `docs/protocole-chat/serveur.md` (§ `speech`, les notes `vault` et `vault_code`) ; `docs/protocole-moi.md` |
| Décisions | 0311, 0316, 0329, 0332, 0399 |

## Les règles à ne pas casser

- **Aucune valeur ici.** Ni un événement, ni un fait, ni ce qu'un outil rend, ni une carte d'accord, ni ses paramètres
  ne portent un mot de passe, des notes, une graine 2FA ou un champ scellé (ADR 0311). Ouvrir une valeur (`unseal*`)
  n'est permis qu'à un adaptateur au moment d'envoyer et à l'API par personne : `test_vault_unseal_stays_out` refuse
  toute ouverture dans `faculties/`, `plugins/`, `runtime/` et `inspector/`.
- **Une entrée ne sert qu'à son propriétaire, ou à qui l'a en partage**, reconnus, en tête-à-tête (`rights.reach`) :
  à personne d'autre, quoi que dise une ligne — une app de la Forge qui tourne pour une personne aussi (son écran, son
  outil en tête-à-tête : `app/domains/forge/vault.py`). Rien dans un salon, rien devant une inconnue. Une entrée ne
  passe qu'entre personnes qui ont un compte (`rights.has_account`).
- **La ligne par défaut est le niveau rangé dans la base** (celui de l'entrée, sinon de sa catégorie ; hors
  catégorie, invisible). Les lignes fines d'un tableau réglé de la sorte `coffres` (celui de l'entrée, sinon de sa
  catégorie — jamais pour une entrée réglée à part, qui a son tableau à elle) passent avant ; le canal et le plafond
  serrent ensuite (`vault_allowance`). « Invisible » : elle ignore que l'entrée existe. **Une ligne ne dépasse jamais
  le niveau rangé, au calcul** (`table_of`, `capped`) : réglée avant que son propriétaire le baisse, elle y est ramenée.
- **La console ne montre ni une valeur ni un identifiant, et l'opérateur ne fait que retirer** (`inspect.py`) : une
  app, un partage, une carte ; ou rendre une entrée invisible. Il ne décide pas d'une demande sur le coffre d'un autre
  (la part d'« À valider » du domaine), et une ligne qu'il règle ne dépasse pas le niveau du propriétaire.
- **Faire passer donne une carte, jamais la valeur.** La note de sa parole (`vault`, `vault_code`) n'ouvre que ce que
  l'API sert à la session de la personne : `e<n>` pour qui a l'entrée, `c<n>` pour une carte donnée.
- **Seul le propriétaire accepte une demande sur son coffre**, quelle que soit la route : le port d'entrée le tient
  (`PortPart.decides`, `KernelPort.resolve_effect`), l'ancienne route des opérateurs comprise ; un opérateur peut au
  plus l'arrêter. À qui ne l'a pas (`vault.pass`, sa carte dans son chat) : refuser, une carte de 24 h, ou partager
  durablement (`decision: "share"` de la trame `approval`, `PortPart.choices`).
- **Une carte accordée, elle l'écrit elle-même** (`initiative.py`, sa décision du 2026-12-02) : une initiative due
  (`CARD_REASON`, `agency.OWED`) vers qui la reçoit ; sa parole emporte la note `vault` (`attach` du candidat). Ce
  plugin ne lui fait dire aucun texte. Une carte échue avant, l'initiative tombe.
- **Oublier une personne supprime son coffre** (`VaultStore.forget`, par `Kernel.forget`) : entrées, versions,
  historique, catégories, partages et cartes donnés ou reçus ; chez les autres, ses gestes restent sous « une personne
  oubliée ».
- **Une app n'a jamais accès d'office** : la Forge demande `vault.link` la première fois, et `vault.use` à chaque usage
  d'une entrée « Sur ton accord ». Ce plugin montre la carte, écrit dans la base, et dit l'issue (`vault.request`) ;
  la valeur, c'est l'adaptateur de la Forge qui l'ouvre, au moment d'envoyer.

## Ses outils (la famille `vault`)

- `vault_search` : ce qu'elle peut connaître des entrées ici — nom, clé pour le code, sorte, à qui, catégorie,
  identifiant, sites, son niveau, les apps acceptées. Cité ; ce qu'elle en tire, une confidence au moins.
- `vault_pass` : à la personne en face, tout de suite (`vault.passed`, la note `vault`) ; à quelqu'un qui l'a déjà,
  rien à faire ; à quelqu'un qui ne l'a pas, la carte d'accord chez le propriétaire.
- `vault_code` : la note `vault_code` ; le serveur calcule le code quand la personne l'ouvre.
- `vault_store` : une entrée neuve dans le coffre de qui le demande, sa valeur tirée par le serveur (`vault.store`,
  après le commit), puis passée. Un nom qu'une de ses entrées connues porte déjà est refusé : elle la renouvelle (une
  entrée invisible ne se trahit pas). Sans catégorie dite, il rend celles du coffre et ne range rien ; l'entrée est au
  moins « Sur ton accord », même dans une catégorie plus fermée (ADR 0399).
- `vault_rotate` : une entrée à elle (un identifiant, une clé d'API), à sa demande comme ranger ; le serveur tire la
  valeur neuve, l'ancienne va aux versions (`vault.rotate`), puis l'entrée est passée. Pas le coffre d'un autre, même
  partagé « modifier ». Son niveau ne change pas ; ranger et renouveler rendent ce qu'elle peut faire de l'entrée.
- Offerts à qui est reconnu en tête-à-tête (`rights.offered`), sous le port `vault`.

## Ses capacités et leurs cartes (`cards.py`)

- `vault.pass` : accepté, une carte à usage limité (`give_card`, `card_us`) ; à qui l'a déjà, rien à écrire. Revient
  au journal en `vault.passed` (la carte, le nom de l'entrée en contenu).
- `vault.store` : l'entrée créée, puis `vault.stored` et `vault.passed`.
- `vault.rotate` : la valeur neuve tirée par le serveur (`VaultPort.edit`), l'ancienne en version, puis `vault.passed`.
- `vault.link` : l'app acceptée sur l'entrée (« Qui s'en sert »). `vault.use` : cet usage-là, inscrit à l'historique.
- L'historique de l'entrée garde chaque demande (en attente, refusée, au nom du délai) et chaque passage, par un
  effet après le commit. `vault.expire` refuse au nom du délai ce qui reste sans accord.
- Les trois issues d'un passage, et accepter ou refuser une app ou un usage : `accepter`, `refuser`,
  `partager_durablement` (`actions.py`), réservées à qui décide.

## Les apps de la Forge et les services MCP

- **Une app** (`docs/moteur/plugins/forge.md`) : ce qui décide vit dans `app/domains/forge/vault.py` (le port
  `ports.vault.AppVault`) — le coffre de qui a confié son projet, le niveau quand elle travaille seule
  (`rights.at_work`) ou devant la personne pour qui elle tourne (qui doit l'avoir), les demandes `vault.link` et
  `vault.use` (`contracts.vault.link_request`, `use_request`, écrites au nom du runtime, la carte chez le
  propriétaire) et leur issue (le fait `vault.request`). L'adaptateur ouvre la valeur au moment d'envoyer, en https,
  vers un site de l'entrée (un joker ne couvre pas un suffixe public), et la masque dans ce qui revient — à chaque
  appel, les valeurs de toutes les entrées où l'app figure (`hidden`, `unseal_to_mask` : sans ligne d'historique). Une
  app à qui un opérateur a retiré sa confiance ne se sert plus du coffre.
- **Un service MCP** (`docs/moteur/plugins/mcp.md`) : son jeton, un en-tête ou une variable pris dans une entrée du
  coffre de qui l'a branché, ouverte par le hub en se connectant, quel que soit le niveau de Mika ; masquée dans ce
  qu'il rend (ses résultats, ses erreurs).
- **Les liens** (« Qui s'en sert ») : une app acceptée, un service qui prend l'entrée ; chacun compte ses envois
  (`Link.uses`). Le propriétaire les retire ; une app effacée, un service retiré les quittent.

## La clé SSH et « Serveurs » (ADR 0332)

- **Une clé SSH ne se tape pas** : le serveur en génère une (Ed25519, ou RSA 4096 pour une très vieille machine ; sans
  phrase de passe par défaut, le sceau du serveur la protège, sinon celle que la personne donne, scellée à côté) ou en
  importe une (OpenSSH, PEM ; Ed25519, RSA de 2048 bits au moins, ECDSA ; `adapters/vault/sshkeys.py`). Une clé
  chiffrée dont l'ouverture coûterait trop (tours bcrypt, PBKDF2, scrypt au-delà des bornes de `check_cost`) est
  refusée sans être ouverte ; l'import et l'ouverture tournent hors de la boucle. `create` refuse la sorte `ssh`, `edit` refuse de changer sa valeur. Sa clé privée et sa phrase de passe sont
  scellées ; sa clé publique (une ligne d'`authorized_keys`) et son empreinte (`SHA256:…`) se lisent en clair.
- **Le bastion l'ouvre par `unseal_ssh_key`**, au moment de se connecter : une seule ligne d'historique, vers la
  machine. Elle compte dans `unseal_to_mask` (clé et phrase), qui rend aussi les anciennes versions d'une entrée :
  un secret changé reste masqué là où l'ancien traîne encore.
- **« Serveurs » naît au premier besoin** (une clé générée ou importée, `servers_category`), pas avec le coffre : un
  coffre sans machine n'en a pas. Mika y est « sur ton accord » ; une entrée `root` y naît invisible, sauf niveau
  donné. Son rôle la retrouve renommée ; supprimée, elle renaît au besoin suivant.
