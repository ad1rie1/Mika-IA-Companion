# « Mika · Navigateur » : son accès au Chrome d'une personne

Une extension posée dans le Chrome de tous les jours d'une personne (`frontend/ExtensionChromeNavigateur/`) se branche
d'elle-même au serveur ; Mika lui demande d'ouvrir une page, de la lire, d'y remplir et d'y cliquer. Quand une page l'arrête,
la personne prend la main sur l'onglet depuis le client web. La décision : ADR 0402. L'installer, ce qu'elle voit d'une
page : son `README.md`. Ce que Mika en fait : `docs/moteur/plugins/browser.md`.

| | |
|---|---|
| Port | `ports/browser.py` (`BrowserPort` ; les actions, les sites `Sites`, les refus `REFUSALS`, ce qui arrête une page `WALLS`, les bornes) |
| Le fil | `adapters/browser/` : `link.py` (les trames d'un navigateur), `__init__.py` (`Browsers` : qui est branché, un par personne, ce qui arrête Mika, qui a la main), `hand.py` (la main : ses gestes, ses images) |
| Le domaine | `app/domains/browser/` : `door.py` (la porte `/api/navigateur`), `desk.py` et `settings.py` (les clés, les sites), `wiring.py`, `api.py`, `hand.py` et `extension.py` (`docs/protocole-moi/navigateur.md`) |
| L'extension | `frontend/ExtensionChromeNavigateur/` : `background.js` (le fil, les gestes, la main), `frontend/ExtensionChromeNavigateur/page/snapshot.js` (lire une page), `frontend/ExtensionChromeNavigateur/page/act.js` (y agir) |

## Les règles à ne pas casser

- **Le navigateur appelle, jamais l'inverse** : rien n'écoute sur le poste de la personne.
- **Les sites se règlent chez Mika** (tous, ou une liste), jamais dans l'extension. Le serveur refuse avant de demander ;
  l'extension, qui les reçoit, le revérifie avant d'ouvrir et après avoir lu : une redirection peut mener ailleurs. Tant
  qu'elle ne les a pas reçus, aucun n'est permis.
- **Ses onglets seulement** : ceux qu'elle a ouverts, et ceux que la personne lui prête. Un autre n'existe pas pour elle
  (`tab`), même son adresse.
- **Agir se fait en deux temps** : `describe` dit ce que des gestes toucheraient, sans rien toucher ; `act` les fait, si
  la page est la même (son jeton : ce document, cette adresse) et chaque élément aussi. L'accord de la personne se
  prend entre les deux, et c'est au plugin de le tenir.
- **Jamais un secret** : un mot de passe, un code reçu, une carte bancaire ne se remplissent pas, même accordés.
- **La main est à la personne seule.** `BrowserPort`, ce que voit le plugin, ne la nomme pas. Pendant ce temps Mika ne
  lit, n'ouvre ni ne ferme cet onglet (`held`) ; une seule main à la fois, la dernière prise l'emporte.
- **Rien de la main ne se garde** : ni image, ni frappe, ni au journal, ni dans les journaux du serveur. L'audit dit
  seulement qu'elle a été prise.
- **La clé** (`mkn_…`) passe dans le premier message, jamais dans l'adresse ; les réglages n'en ont que l'empreinte.
  Changée ou retirée, le fil qu'elle avait ouvert se ferme. L'oubli d'une personne efface sa clé et ses sites.
- **Une personne, un navigateur** : le dernier branché garde la place, l'autre reçoit 4409 et s'arrête, sinon les deux
  se chasseraient sans fin.
- **Ce qui en vient n'est pas cru sur sa forme** : chaque champ est relu et borné ; une trame illisible ferme le fil.
- **Rien d'une page ne se range** : ce qui arrête Mika (`stuck` : le site, le titre) ne vit qu'en mémoire.
- **`ask` ne lève jamais** : pas de navigateur, coupé en route, trop lent, trop à la fois reviennent avec leur raison.
- **Jamais en clair sur Internet** : la règle du coffre (`secure_transport`), https ou le réseau local.

## Le protocole

Une WebSocket vers `/api/navigateur`, depuis une origine d'extension ; chaque trame est un objet JSON (`type`), 512 Ki
caractères au plus, sauf l'image de la main, binaire. Un type inconnu s'ignore, des deux côtés.

| Sens | Trame | Ce qu'elle dit |
|---|---|---|
| extension → | `hello {key, version, browser, paused}` | la première, dans les 10 s |
| ← serveur | `welcome {name, language, sites}` | admise : le nom de Mika, la langue de l'installation, où elle peut aller |
| ← serveur | `sites {all, hosts}` | la personne vient de changer ses sites |
| extension → | `state {paused}` | la personne vient de couper Mika, ou de la rebrancher |
| ← serveur | `do {id, action, args}` | une demande |
| extension → | `done {id, ok, page, tab, tabs, plan}` ou `done {id, ok: false, why, host, tab, step}` | sa réponse, ou pourquoi rien (`step` : le geste en cause) |
| ← serveur | `drop {id}` | plus personne n'attend cette réponse |
| extension → | `wall {tab, url, title, wall}` | ce qui arrêtait un de ses onglets a changé ; `wall` vide : c'est passé |
| les deux | `ping` | un signe de vie toutes les 20 s : il garde aussi l'extension éveillée |

| Action | Ses arguments | Ce qu'elle rend |
|---|---|---|
| `tabs` | — | ses onglets : `{tab, url, title, lent}` |
| `open` | `url`, ou `tab` et `ref` (un lien) ; `max` | la page, une fois chargée et calme |
| `read` | `tab`, `start`, `find`, `max` | la page telle qu'elle est maintenant |
| `close` | `tab` | rien ; un onglet prêté lui revient ouvert |
| `describe` | `tab`, `steps` (`{ref, do, value}`), `max` | `plan` : ce que chaque geste toucherait ; ou la page, si un contrôle ou une connexion l'arrête |
| `act` | `tab`, `token`, `steps` (ceux du plan) | `tab` : l'onglet où ça a mené |
| `hold` | `tab` (0 : celui qui arrête Mika, sinon le dernier) | la personne prend la main ; jamais demandé par Mika |
| `release` | — | elle la rend |

Une page : `{tab, url, title, lent, text, start, end, total, found, wall, frames}`. `text` est une fenêtre de son texte
visible, où liens, boutons et champs portent un repère (`[12→ Voir le produit]`) ; un repère vaut tant que le document
vit. `wall` : `captcha` ou `login`. `frames` : les sites des cadres, qu'elle ne lit pas.

### Les gestes

`do` : `fill`, `choose`, `check`, `uncheck`, puis `click` ou `enter`, un seul et en dernier. Un plan :
`{tab, url, title, token, language, pays, steps}` ; chaque geste y dit l'élément (sa sorte, son nom), ce qui s'y
mettrait et ce qui s'y trouve, où mène un lien, le texte autour, le bouton qu'« Entrée » presserait. `pays` : la page
demande une carte bancaire. Un plan dont un seul geste ne se lit pas ne vaut rien.

| Refus | Ce qui s'est passé |
|---|---|
| `ref`, `unfit`, `off`, `value`, `secret` | le geste `step` ne peut pas se faire : rien n'est touché |
| `changed` | la page n'est plus celle qui a été décrite : rien n'est touché |
| `partly` | elle a changé en route : rempli, au moins en partie, mais le clic n'est pas parti |
| `dialog` | le clic est parti ; la page a ouvert une fenêtre de Chrome qui attend quelqu'un |
| `late`, un fil coupé | on ne sait pas jusqu'où c'est allé : c'est peut-être parti |

Un clic vient d'un script, pas d'une souris : un lien vers un onglet neuf s'ouvre dans le même, une fenêtre que la page
ouvre peut être bloquée par Chrome. L'onglet qu'un clic a ouvert se sait par `webNavigation` : `openerTabId` nomme
l'onglet affiché, pas celui qui ouvre.

### La main

| Sens | Trame | Ce qu'elle dit |
|---|---|---|
| extension → | `holding {tab, url, title, tabs}` | l'onglet qu'elle tient, à la prise et à chaque changement de page |
| extension → | une image binaire | un en-tête de 12 octets, grand-boutiste (onglet 32 bits, largeur et hauteur de la page 16 bits chacune, numéro 32 bits), puis un JPEG ; 3 Mio au plus |
| ← serveur | `seen {seq}` | cette image est affichée : l'extension en laisse venir une autre |
| ← serveur | `hand {tab, events}` | ses gestes (leur forme : `docs/protocole-moi/navigateur.md`), relus un à un par le serveur |
| ← serveur | `go {how}` | `back` ou `reload` |
| extension → | `dropped {why}` | la main est perdue : `closed` (l'onglet), `cancelled` (le bandeau de Chrome), `failed` |

- L'onglet reste à l'arrière-plan : Chrome le dessine et prend ses gestes par le débogueur, cadres d'un autre site
  compris (un captcha y vit). `Runtime` n'est jamais activé : des sites s'en servent pour reconnaître un robot.
- Une page immobile n'envoie qu'une image au départ, et parfois aucune : l'extension la redemande.
- Une fenêtre que la page ouvre (« Se connecter avec… ») passe à la main, puis l'onglet revient quand elle se ferme.

### Les fermetures

| Code | Le serveur ferme parce que |
|---|---|
| 4400 | une trame ne se lit pas |
| 4401 | la clé n'est celle de personne, ou vient de changer |
| 4403 | en http, hors du réseau local |
| 4408 | rien n'a été présenté à temps |
| 4409 | un autre navigateur de la même personne vient de se brancher |
| 4429 | trop d'échecs, ou trop d'inconnues à la fois, de cette adresse |
| 1008 | l'origine n'est pas une extension |
| 1001 | le serveur s'arrête : elle se rebranche d'elle-même |

Sur 4401, 4403, 4409 et 1008, l'extension n'insiste pas : elle attend la personne (« Se rebrancher »).
