# § 8. Ses services MCP

Les services MCP que tu branches toi-même, et ceux qu'on te partage. Le code fait foi dans
`app/domains/tools/api.py` ; ce que Mika en offre se lit dans la matrice (§ 6) ; ce que le moteur en fait :
`docs/moteur/plugins/mcp.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/mcp/services` | tes services, et ceux qu'on te partage |
| `POST /api/moi/mcp/plug` | brancher un service |
| `POST /api/moi/mcp/test` | rouvrir une session et relire ses outils |
| `POST /api/moi/mcp/tools` | choisir ses outils |
| `POST /api/moi/mcp/save` | le régler |
| `POST /api/moi/mcp/remove` | le retirer |

## Les règles à ne pas casser (ADR 0129, 0192, 0236, 0329)

- Un service branché ici est à toi (`McpServer.owner`) et **distant** : une adresse https. Un service local, qui lance
  une commande sur la machine, reste aux opérateurs.
- Il naît avec une seule ligne d'accès, la tienne (un outil qui lit : `seule` ; qui agit : `carte`, elle te demande ;
  ce qu'elle y lit : `prive`), la ligne par défaut fermée. Ses outils arrivent coupés, à choisir un par un.
- Ses en-têtes secrets ne partent jamais vers un autre serveur que celui de son adresse, comme le mot de passe d'une
  boîte (§ 7). Pris dans le coffre, ils ne sont qu'une référence : la valeur ne sort jamais par l'API.
- Pour qui n'est pas opératrice : une adresse sur Internet seulement (400), un nombre de services borné (409).
- Un service inconnu, ou pas à toi : 404. Les services pas branchés : 503.

## `GET /api/moi/mcp/services`

`{"plugged", "items", "received"}`.

- `items`, tes services : `name`, `purpose`, `when_to_use`, `enabled`, `url`, `headers` (des en-têtes sont gardés,
  jamais rendus), `vault` (ce qu'il prend dans ton coffre : `target`, `entry`, `name`, `prefix`, `ok` — l'entrée est
  dans ton coffre et accepte encore le service), `state` (`jamais`, `connecte`, `erreur`, `panne`, `incomplet`,
  `inactif`), `detail`, `tools`, `access` (ses lignes), `default` (sa ligne par défaut).
- Un outil : `remote`, `name`, `description`, `choice` (`non`, `lecture`, `action` ; vide : jamais choisi), `new`,
  `changed`.
- Une ligne d'accès, en codes et en mots : `who`, `when`, `read`, `act`, `keep`, `read_words`, `act_words`,
  `keep_words`, `tools`, et `mine` (elle ne désigne que toi : ta ligne, pas un partage).
- `received`, ceux qu'on te partage (§ 9), en lecture : `name`, `purpose`, `enabled`, `state`, `tools` (ses outils
  servis : `remote`, `name`, `description`, `choice`), `level` (`lire`, `servir`), `line` (ta ligne d'accès),
  `owner_name`. Ni `url`, ni `headers`, ni `detail`.

## Écrire

- **`plug`** : `name`, `purpose`, `url`, `headers?`, `vault?`, `when_to_use?` → `name`. `name` : des minuscules, chiffres et
  `_`, en commençant par une lettre ; déjà pris : 400. `url` : une adresse https (400 sinon). Une création redite avec
  la même clé d'envoi ne refait rien.
- **`test`** : `name` → `{"ok", "message"}`. Borné avec les tests et les relèves (429, § 1).
- **`tools`** : `name`, `choices` (`{"<outil>": "non" | "lecture" | "action"}`) → `decided`. Un outil nouveau ou
  changé se décide tel que le service le propose maintenant ; un outil déjà choisi change de choix ; un outil que le
  service ne propose pas : 400.
- **`save`** : `name`, `values` (`purpose`, `when_to_use`, `enabled`, `url`, `secret_headers`, `clear_headers`,
  `vault`). Des en-têtes laissés vides restent, `clear_headers: true` les retire. Une adresse qui mène ailleurs (un
  autre hôte, schéma ou port) redemande les en-têtes gardés : 400 sur `secret_headers` (ou `vault`) tant qu'ils ne
  sont ni redonnés ni retirés ; un autre chemin sur le même serveur, non.
- **`vault`** (ADR 0329) : la liste entière de ce qu'il prend dans ton coffre, `[{target, entry, prefix?}]` —
  `target` : `entete:<Nom>` ; `entry` : une entrée de ton coffre (400 sinon) ; `prefix` : ce qui précède la valeur
  (`Bearer `). Pris dans le coffre, un en-tête passe avant un en-tête collé du même nom ; `[]` n'en prend plus aucun.
  Le service figure sur chaque entrée qu'il prend (« Qui s'en sert »), la quitte quand il ne la prend plus ou qu'on
  le retire ; s'il en est retiré depuis le coffre, il ne s'y connecte plus avant qu'on la choisisse de nouveau. La
  console vise aussi le jeton (`jeton`) et une variable d'un service lancé ici (`variable:<NOM>`).
- **`remove`** : `name`. Il n'est plus joint ni offert ; retiré entre-temps ailleurs : 400.
