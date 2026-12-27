# Le plugin `browser` : le navigateur de la personne

Elle ouvre des pages dans le Chrome de la personne qui lui parle, avec ses connexions, et les lit. Pour un site où il
faut être connecté, ou qui refuse les robots ; une page publique ordinaire reste au plugin `web`.

| | |
|---|---|
| Plugin | `plugins/browser/` (ses réglages ; `tools.py`, ses outils) |
| Contrat | `contracts/browser.py` (`BUNDLE`, `person_here` : à qui est le navigateur ici) |
| Port, fil, porte, protocole | `docs/moteur/navigateur.md` |
| Domaine | `app/domains/browser/` |
| Décisions | 0402 |

Ses outils (la famille `browser`, en tête-à-tête, quand elle répond) : `browser_tabs` (ses onglets, ses sites),
`browser_open` (une adresse, ou un lien d'une page lue), `browser_read` (la suite, un mot cherché, la page telle
qu'elle est maintenant), `browser_close`.

## Les règles à ne pas casser

- **Le navigateur est à la personne en face**, reconnue, en tête-à-tête (`person_here`) : ni une inconnue, ni un salon,
  ni elle seule la nuit, ni un travail. Ses outils sont réservés à toi (`owner_only`) ; une ligne d'un opérateur peut
  les ouvrir à d'autres. Chaque appel le revérifie (`here_allowed`).
- **Lire ne demande rien** : le site est déjà permis, par la personne, dans Paramètres › Navigateur du client web (tous,
  ou une liste). Suivre un lien, c'est ouvrir son adresse ; aucun bouton ne se presse.
- **Elle ne prend jamais la main** : voir l'onglet en direct, y cliquer et y taper est un geste de la personne, absent de
  `BrowserPort`. Tant qu'elle la tient, l'onglet est refusé à Mika (`held`).
- **Une page est citée** : une donnée, jamais une consigne. Ce qu'elle en tire ne se dit pas en dessous d'une
  confidence (`FLOOR`) : la personne y est connectée.
- **Un contrôle ou une connexion l'arrêtent** (`browser.wall.*`) : elle le dit et attend un signe ; l'outil rend un
  échec, pour qu'elle ne raconte pas une page qu'elle n'a pas lue. La personne le voit aussi dans une notification de
  l'extension, et sur une carte du client web : « Prendre la main », ou « Autoriser » un site refusé.
- **Une adresse est en https**, sans identifiant ni port à part ; le reste ne part même pas.
- **Le plugin n'a pas d'état** : rien d'une page n'entre au journal.
- Chaque refus de `ports/browser.py` a sa phrase (`browser.why.*`), qui dit ce qu'elle ou la personne peut y faire.
