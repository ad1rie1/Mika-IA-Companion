# Le chat : le transport web

L'adaptateur web porte les comptes et les sessions, le chat (`/ws`), les portes à clé des clients extérieurs et les
notifications du téléphone. Le format des trames : `docs/protocole-chat.md`.

| | |
|---|---|
| Adaptateur | `adapters/web/` |
| Routes | `app.py` (`create_app`, `WebConfig`), `auth_routes.py` (`/auth/*`), `doors.py` (portes à clé), `chat_session.py` (`/ws`) |
| Sessions | `session.py` (cookies, CSRF, `account_of`), `accounts.py` (`Accounts.session`, `Accounts.token`) |
| Livraison | `hub.py` (les connexions), `protocol.py` (les trames), `push.py` et `adapters/push/` (Firebase) |
| Décisions | 0056, 0060, 0062, 0077, 0135, 0213 |

## Les règles à ne pas casser

- **Une réponse ne part qu'aux connexions de sa personne**, un murmure qu'à celles de sa cible ; une seule voix sonne
  entre deux onglets. Une absente rattrape par l'historique, jamais par une diffusion.
- **Ce qui fait valoir une session ou un jeton est dans `Accounts.session` et `Accounts.token`**, que tous les
  chemins lisent. Une session révoquée ferme ses WebSockets.
- **Le premier venu ne devient pas opérateur** (ADR 0135) : le premier compte se crée sur la page de connexion, et
  depuis une autre machine elle demande le code de premier démarrage que `serve` écrit au journal.
- **On lui écrit par une application dédiée et un compte** : pas de Telegram (ADR 0060).
- **Une connexion n'est pas une présence** : un client dit qu'il est là ou non (`X-Mika-Presence`, trame `presence`).

## Les portes à clé (ADR 0213)

- Teams, le téléphone, les réveils, les prêts et la console en MCP prennent leur machinerie dans
  `adapters/web/gate.py` (empreintes, comparaison en temps constant, `SlidingWindow`). Les trois premiers rendent
  leurs issues par `ports/gate.py`, que `GATE_STATUS` dit en HTTP ; ce qui les reçoit : `app/domains/<nom>/desk.py`.

## Le fil

- Il porte l'empreinte de sa vie (`life`) : un navigateur dont le curseur la dépasse repart de zéro. Une réponse
  qui n'a pas pu venir est `no_reply`, sa cause dite à une opératrice seulement (ADR 0056).
- Un **compte extérieur** (`ext_…`, canal `external`) est stable mais ne prouve pas qui le tient : une messagerie
  avec ses salons publics.

## L'application Android (ADR 0062, 0077)

- Un jeton par identifiant et mot de passe (`POST /auth/token`) ; un jeton `mobile` fait de son compte une
  messagerie : elle peut lui écrire absente.
- Fermée, l'application ne garde rien d'ouvert : ce que Mika lui dit part par Firebase (`POST /auth/push`), scellé
  pour ce seul téléphone, à chaque téléphone du compte qui ne la regarde pas.
- La console ferme les sessions d'un compte d'un geste (`Accounts.close_sessions`) ; ses jetons restent.
