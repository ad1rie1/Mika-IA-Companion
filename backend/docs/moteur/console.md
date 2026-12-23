# La console : `/admin/`, côté moteur

Le back-office des opérateurs : ce que les facultés déclarent, rendu par l'inspecteur, et des pages dessinées à la
main là où une question les traverse. Ce que montre chaque page : `docs/console-carte.md` ; le thème et la
disposition : `.claude/rules/console.md`.

| | |
|---|---|
| Inspecteur | `inspector/` (`ui.py`, `catalog.py`, `render.py`, `pages/`, `mcp.py`) |
| Carte et menu | `app/console.py`, `app/console_menu.py` |
| Pages dessinées | `app/handmade/` ; gabarits `inspector/templates/handmade/`, feuilles `inspector/static/handmade/` |
| Réglages | `app/settings_sections/` (une rubrique par module), `inspector/pages/settings_form.py` |
| D'un domaine | `app/domains/<nom>/console/` (sa `ConsolePart`, ses gabarits) |
| Droits | `docs/moteur/droits.md` |
| Décisions | 0025, 0029, 0042, 0045, 0103, 0121, 0122, 0123, 0126, 0173, 0177, 0178, 0202, 0206, 0218, 0219, 0230, 0234, 0237, 0289, 0292, 0304 |

## Les règles à ne pas casser

- **Les facultés déclarent la console** : vues (`@f.inspect(section=…)`), onglets des fiches, actions journalisées
  (`@f.action` : origine extérieure, garde, audit), vitaux, badges, courbes (`@f.series`). Toute table est paginée.
- **Ce qu'une faculté ajoute se nomme** dans `app/console.py` (section, raison, veto, processus, événement, effet,
  enrichisseur) : un test d'architecture le vérifie (ADR 0042, 0045).
- **L'inspecteur n'importe aucune faculté** : ce qui les croise lui est donné par la composition (`InspectorDeps`).
- **Le menu fait foi** (ADR 0202) : une destination porte le nom de son lien, et le fil d'Ariane part de la rubrique
  du lien qui y mène (`catalog.menu_place`, un seul constructeur : `Pages.trail`).
- **Tout est dessiné** (ADR 0121, 0177) : un onglet qui ne reconnaît plus ses blocs rend la main à la console. Seules
  les vues de la Forge gardent son rendu (`ConsolePart.plain`) : leur interface est un contrat.
- **Une fiche dessinée déclare ce qu'elle lit à côté des blocs de sa faculté**, nom par nom avec sa raison, dans
  `tests/protocol/test_drawn_fiches.py` (ADR 0218).
- **Gabarits et feuilles se rangent sous la clé de leur destination**, jamais sous un nom anglais
  (`tests/protocol/test_drawn_pages.py`).
- **Une correction n'est pas un moment de sa vie** (ADR 0230) : ni émotion, ni calibration, ni leçon.
- L'ancienne adresse `/inspecteur/…` mène à la même page (308, ADR 0237).

## Le menu (ADR 0178, 0202)

- L'accueil et ses rubriques ; une destination à onglets y est une colonne, ses onglets lus dans sa barre ; Système
  range ses pages en colonnes (`MenuLink.column`).

## Les pages dessinées (ADR 0121, 0177, 0218)

- Dans `app/handmade/` : l'accueil (`home.py`), En ce moment (`now.py`), Personnes (`app/handmade/tabs/people.py`), la
  fiche d'une personne (`person/`), À valider (`waiting.py`), les droits (`rights.py`, `access.py`).
- Les fiches d'objets : celles du cadre dans `app/handmade/subjects/`, celles d'un domaine dans sa console
  (`ConsolePart.overviews`) ; elles lisent la vue de leur faculté dans ses blocs. Une fiche qui échoue retombe sur
  ses autres onglets.
- Les onglets des destinations : un module par destination dans `app/handmade/tabs/`, réunis par `DRAWN`
  (`app/handmade/pages.py`) ; chacun lit les blocs de sa faculté par `Got` et dessine son gabarit.
- Les autres pages et panneaux passent par les mêmes macros (`handmade/shared/drawn.html`).

## Les réglages (ADR 0173, 0206, 0219)

- Des modèles pydantic annotés (`Knob`), découpés en sous-pages d'un seul sujet : sous Réglages, ou derrière la roue
  de la destination dont elles règlent le plugin (`SettingsPage.home`, `Destination.gear`), enregistrées toujours
  sous Réglages.
- Un champ ne se montre que s'il sert (`only`, `only_any`, `unless`) ; un secret n'est jamais réaffiché ; une liste
  nommée déclare sa règle (`key_pattern`, `key_rule`) et son nom (`noun`).
- Un enregistrement recharge le service vivant ; un échec au rechargement est défait.
- Les paramètres internes ont une page par faculté, qui dit d'où vient chaque valeur.

## Corriger, réparer, comprendre (ADR 0230, 0234)

- Corriger sa mémoire sans rien réécrire ni effacer (`faculties/memory/actions.py`) : une promesse tenue, l'issue
  d'un moment, un souvenir démenti (`memory.retracted`).
- Réparer là où la panne se voit : « Reconstruire » une tranche (`Mind.rebuild`, en ligne), « Réessayer maintenant »
  un processus (`Scheduler.retry_now`).
- « Pourquoi a-t-elle dit ça ? » (`/admin/parole/<seq>`) : la cause, l'arbitre, son humeur, chaque section
  (`ComposeTrace.anchors`), le contexte, les outils, sa réponse pas à pas (`runtime/traces.py`). « Rejouer avec… »
  renvoie ce prompt à un autre fournisseur, sans rien livrer ni garder. « Que ferait-elle ? » n'écrit rien.
- La constellation (`/admin/constellation`, `app/constellation.py`, ADR 0103) : sa mémoire en une boule de points, et
  ce qui la parcourt en direct.

## Ses outils et ses points MCP (ADR 0122, 0123, 0126, 0289, 0304)

- Outils › Ce qu'elle peut faire, famille par famille (`inspector/pages/families.py`) ; la fiche d'un outil en change
  la place (`inspector/pages/tools.py`, `console.outils.place`). Un service MCP se règle sur sa fiche
  (`app/domains/tools/console/subject.py`).
- **La console en MCP** (`/mcp/console/`, `inspector/mcp.py`, jeton d'opérateur) : vues, fiches, `pourquoi`, une
  liste blanche de pages (`PAGES`, `SERVABLE`), la file À valider (`a_valider`). Jamais un formulaire ni une action.
- **Ses outils prêtés** (`/mcp/pret/<nom>`, `app/domains/tools/lending.py`) : parmi ce que la porte offre à
  l'opératrice qui a déclaré le point, avec ses droits ; une séance sans modèle, arguments vérifiés comme dans la
  boucle (`checked_args`), en boucle locale. La séance porte le nom du point (`vocab.episodes.lent_episode`), que les
  propriétaires relisent sur ce qu'elle demande ; un acte sur accord attend la carte dans l'appel, moins longtemps que
  l'agent ne patiente (`ANSWER_WITHIN_S`, `CLIENT_TIMEOUT_MS`, ADR 0394).
- **Le point MCP d'une personne** (`/mcp/moi`, `app/domains/projects/docs_mcp.py`, ADR 0292) : un jeton de compte,
  ses droits relus à chaque appel ; la documentation de ses projets. Un jeton `tool` n'ouvre que ce point.
