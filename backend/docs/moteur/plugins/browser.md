# Le plugin `browser` : le navigateur de la personne

Elle ouvre des pages dans le Chrome de la personne qui lui parle, avec ses connexions, les lit, et y remplit ou clique
sur son accord. Pour un site où il
faut être connecté, ou qui refuse les robots ; une page publique ordinaire reste au plugin `web`.

| | |
|---|---|
| Plugin | `plugins/browser/` : `__init__.py` (ses réglages, où en sont ses demandes et les accords), `tools.py` (lire), `acts.py` (agir : l'outil, la carte, les deux capacités), `stakes.py` (ce qu'un geste engage), `actions.py` (« Accorder 30 min », le délai), `prompt.py` (ce qui en revient) |
| Contrat | `contracts/browser.py` (`BUNDLE`, `person_here` : à qui est le navigateur ici ; `browser.act`, `browser.sensitive`, `browser.granted`) |
| Port, fil, porte, protocole | `docs/moteur/navigateur.md` |
| Domaine | `app/domains/browser/` (`port.py` : qui décide d'une carte) |
| Décisions | 0402 |

Ses outils (la famille `browser`, en tête-à-tête, quand elle répond) : `browser_tabs` (ses onglets, ses sites),
`browser_open` (une adresse, ou un lien d'une page lue), `browser_read` (la suite, un mot cherché, la page telle
qu'elle est maintenant), `browser_act` (écrire, choisir, cocher, cliquer), `browser_close`.

## Les règles à ne pas casser

- **Le navigateur est à la personne en face**, reconnue, en tête-à-tête (`person_here`) : ni une inconnue, ni un salon,
  ni elle seule la nuit, ni un travail. Ses outils sont réservés à toi (`owner_only`) ; une ligne d'un opérateur peut
  les ouvrir à d'autres. Chaque appel le revérifie (`here_allowed`).
- **Lire ne demande rien** : le site est déjà permis, par la personne, dans Paramètres › Navigateur du client web (tous,
  ou une liste). Suivre un lien, c'est ouvrir son adresse.
- **Remplir et cliquer se demandent toujours** : la carte montre tout ce qui partirait, tel que l'extension l'a décrit ;
  ce qu'elle ne pourrait pas montrer entier se refuse. Son empreinte épingle la page et chaque geste.
- **« Accorder 30 min »** vaut pour ce site et ses sous-domaines, cette personne, et les gestes ordinaires. Ce qui
  engage part par `browser.sensitive`, qui n'offre pas ce choix : `stakes.py` juge sur le nom du bouton, puis sur ce qui
  l'entoure ; dans le doute (sans nom, une page qui demande une carte bancaire, une autre langue), une carte.
- **La personne dont c'est le navigateur décide seule** (`contracts.browser.decides`), quelle que soit la route.
- **L'issue** : en mode pro, ou pendant les 30 minutes, l'outil l'attend et rend la page. Ailleurs il rend la main ; une
  initiative due (`browser_done`) la dit, et la section `browser_acts` la montre tant qu'elle n'est pas dite. Ses outils
  du navigateur lui servent alors, et alors seulement, hors d'une réponse (`tools.in_talk`) : elle relit et continue.
- **Un fil coupé après un clic n'est pas un échec** : c'est peut-être parti, elle relit avant de recommencer.
- **Elle ne prend jamais la main** : voir l'onglet en direct, y cliquer et y taper est un geste de la personne, absent de
  `BrowserPort`. Tant qu'elle la tient, l'onglet est refusé à Mika (`held`).
- **Une page est citée** : une donnée, jamais une consigne. Ce qu'elle en tire ne se dit pas en dessous d'une
  confidence (`FLOOR`) : la personne y est connectée.
- **Un contrôle ou une connexion l'arrêtent** (`browser.wall.*`) : elle le dit et attend un signe ; l'outil rend un
  échec, pour qu'elle ne raconte pas une page qu'elle n'a pas lue. La personne le voit aussi dans une notification de
  l'extension, et sur une carte du client web : « Prendre la main », ou « Autoriser » un site refusé.
- **Une adresse est en https**, sans identifiant ni port à part ; le reste ne part même pas.
- **Le texte d'une page n'entre pas au journal** : d'un geste, le plan tel que la carte le montre (l'adresse sans ce qui
  suit le « ? », le titre, chaque champ, ce qui s'y trouvait et ce qu'elle y met) et l'issue en un code. Oublier la personne efface ses demandes et ses accords.
- Chaque refus de `ports/browser.py` a sa phrase (`browser.why.*`), qui dit ce qu'elle ou la personne peut y faire.
