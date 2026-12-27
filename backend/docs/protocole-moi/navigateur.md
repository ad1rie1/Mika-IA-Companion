# § 18. Navigateur

Ton Chrome, où Mika ouvre et lit des pages par l'extension « Mika · Navigateur » (ADR 0402) : s'il est branché, où elle
peut y aller, ce qui l'arrête, la main que tu y prends à distance, la clé de l'extension, l'extension à télécharger. Le
code fait foi dans `app/domains/browser/api.py` et `hand.py` ; ce que le serveur et l'extension se disent :
`docs/moteur/navigateur.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/navigateur` | où en est ton navigateur |
| `POST /api/moi/navigateur/sites` | où Mika peut aller |
| `POST /api/moi/navigateur/allow` | un site de plus |
| `POST /api/moi/navigateur/settle` | ne plus montrer ce qui l'arrête |
| `GET /api/moi/navigateur/extension` | l'extension, en zip |
| `POST /api/moi/navigateur/key` | une clé neuve |
| `POST /api/moi/navigateur/revoke` | retirer la clé |
| `/api/moi/navigateur/main` (WebSocket) | prendre la main sur un onglet |

**`GET /api/moi/navigateur`** → `{"plugged", "owner", "key", "sites", "browser", "stuck", "extension"}`.

- `owner` : tu es une de ses propriétaires. Mika ne se sert d'un navigateur qu'avec elles, sauf si un opérateur l'ouvre
  à d'autres.
- `key` : `{"hint", "created_at"}`, jamais la clé ; `null` sans clé.
- `sites` : `{"all", "hosts"}`. `all` : partout ; sinon ces sites, chacun avec ses sous-domaines. Au départ, aucun.
- `browser` : `null` tant qu'il n'est pas branché ; sinon `{"version", "browser", "paused", "since"}`. `paused` : tu as
  coupé Mika dans l'extension.
- `stuck` : ce qui arrête Mika, `[{"key", "kind", "host", "tab", "title", "since"}]`. `kind` : `captcha`, `login`, ou
  `site` (pas permis). `tab` : l'onglet où prendre la main, `0` sans onglet. Une ligne s'en va d'elle-même quand la page
  passe, que l'onglet se ferme ou que le site est permis ; rien n'en survit à un redémarrage.
- `extension` : `{"version"}`, celle que le serveur a à côté de lui ; `null` s'il ne l'a pas.

**`POST /api/moi/navigateur/sites`** `{"all", "hosts"}` — 200 sites au plus. Une adresse collée devient son site
(`https://www.exemple.fr/page` : `exemple.fr`) ; ce qui n'en est pas un rend 400, avec `fields.hosts`. La liste reste
gardée quand `all` est vrai. **`POST …/allow`** `{"host"}` y ajoute un site. L'extension l'apprend aussitôt.

**`POST /api/moi/navigateur/settle`** `{"key"}` — la ligne ne se montre plus ; rien n'est passé pour autant.

**`GET /api/moi/navigateur/extension`** — le zip `mika-navigateur-<version>.zip`, fait à la demande depuis
`frontend/ExtensionChromeNavigateur/`, à qui est connecté ; il crée un dossier `mika-navigateur`, à charger « non
empaquetée ». Pas de dossier : 404.

**`POST /api/moi/navigateur/key`** → `{"key"}`, montrée cette fois seulement. L'ancienne ne vaut plus : le navigateur
qu'elle avait branché se débranche. **`POST /api/moi/navigateur/revoke`** — 409 s'il n'y avait pas de clé.

Le direct : `navigateur` part à toi seule quand ton navigateur se branche, se débranche ou se coupe, quand ses sites
changent, et quand quelque chose arrête Mika ou ne l'arrête plus. Une clé neuve ou retirée part en `settings`.

## Prendre la main

`/api/moi/navigateur/main` montre l'onglet en images et y porte tes gestes. Rien de ce qui passe n'est gardé, ni montré
à Mika ; seule la prise est auditée. La session se vérifie comme pour le terminal d'un serveur (§ 17) : elle est
relue tant que dure la main. Fermée d'office : 1008 (une origine étrangère), 4401 (pas de session), 4403 (en http hors
du réseau local).

| Sens | Trame | Ce qu'elle dit |
|---|---|---|
| toi → | `open {tab}` | la première, dans les 10 s ; `0` : l'onglet qui arrête Mika, sinon le dernier |
| ← serveur | `holding {tab, url, title, tabs: [{tab, title}]}` | l'onglet que tu tiens, et les autres que tu peux regarder ; à chaque changement |
| ← serveur | une image binaire | un en-tête de 12 octets, grand-boutiste (onglet 32 bits, largeur et hauteur de la page 16 bits chacune, numéro 32 bits), puis un JPEG |
| toi → | `seen {seq}` | cette image est affichée ; sans lui, les suivantes attendent quelques secondes |
| toi → | `hand {tab, events}` | tes gestes, 64 par trame au plus ; ils ne valent que pour l'onglet `tab` |
| toi → | `look {tab}` | tenir un autre onglet |
| toi → | `go {how}` | `back` ou `reload` |
| ← serveur | `end {why}` | tu ne tiens plus rien, puis la connexion se ferme |

- Un geste est `{"t": …}` : `down`, `up`, `move` (`x`, `y`, `b` le bouton, `n` le nombre de clics) ; `wheel` (`x`, `y`,
  `dx`, `dy`) ; `key` (`down`, `key`, `code`, `vk`, `text`) ; `text` (un texte collé ou composé, 4 000 caractères au
  plus). `m` : les touches tenues (1 Alt, 2 Ctrl, 4 Méta, 8 Maj). Les positions sont en pixels de la page.
- `why` : `away` (pas branché), `paused`, `tab` (cet onglet n'est plus à Mika), `taken` (tu l'as prise ailleurs),
  `closed` (l'onglet), `cancelled` (« Annuler », dans le bandeau de Chrome), `signed_out`, `left` (ton navigateur s'est
  débranché), ou une autre raison de `ports/browser.py`.
- Fermer la connexion rend la main.
