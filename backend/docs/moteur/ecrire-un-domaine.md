# Écrire un domaine

Un domaine est un sujet que plusieurs couches servent chacune à sa place (son plugin ou sa faculté, son contrat, son
port, son adaptateur) et que la couche `app` relie : ses réglages, son câblage, ses routes de `/api/moi`, sa part du
direct, ses pages de console, sa commande (ADR 0310). Tout ce qu'`app` sait de lui vit dans `app/domains/<nom>/`,
et sa **fiche** (`Domain`, dans le `__init__.py` de ce dossier) dit ce qu'il apporte. Le reste d'`app`, le cadre,
parcourt `DOMAINS` et ne nomme aucun domaine. Ajouter un domaine, c'est écrire son dossier, pas retoucher le
serveur, les réglages ou la console.

## Ce qui est un domaine

- Les facultés du cœur (la mémoire, l'identité, l'affect…) n'en sont pas : aucune fiche ne les porte, et le cadre
  les lit directement ; la mémoire, par sa porte (`contracts/memory.py`).
- Une passerelle de fournisseurs est un domaine quand un seul plugin la sert (ADR 0317) : les dessins,
  `app/domains/imaging/`. La passerelle des modèles sert tout le moteur et reste au cadre.
- Plugin ou faculté, selon la confiance. Ce qui apporte le dehors (un mail, un message, un flux) est un plugin :
  ses sections en zone volatile, ce qui vient d'ailleurs cité. Ce qui est à elle est une faculté, comme les projets.
- Ses types et ses règles pures vont dans son **port** quand son monde vit dans une base à côté du journal
  (`ports/agenda.py`, `ports/mail.py`), dans son **contrat** quand il vit au journal (`contracts/trips.py`).

## Trois règles

- **Une fiche n'importe rien d'`app`.** Elle nomme les modules de ses parts par leur nom pointé ; le cadre les
  importe au moment d'assembler et y lit un nom convenu.
- **Rien n'est généré ni découvert.** Chaque page garde son gabarit et sa feuille, écrits à la main. `DOMAINS` est
  une liste écrite, dans un ordre voulu.
- **Un domaine n'en nomme un autre que s'il le déclare** (`Domain.needs`), dans son dossier d'`app` comme dans ses
  paquets du dessous. La fiche ne sert qu'à le dire : ni l'ordre, ni le câblage, ni la sauvegarde ne lisent `needs`.

## Ce qu'un domaine peut apporter

Tout est facultatif. Chaque forme est décrite champ par champ dans `app/domains/domain.py`.

| Ce qu'il a | Module de son dossier | Ce que le cadre y lit | Dans sa fiche |
|---|---|---|---|
| Sa base à côté du journal | ses révisions dans `app/migrations/<base>/` | | `base=` |
| Ses dossiers du dossier de données, et ce que la sauvegarde en fait | | | `places=` |
| Ses réglages d'exploitation, les tableaux de droits de ses ressources | `settings.py` | `SETTINGS`, une `SettingsPart` | `settings=` |
| Ce que le serveur construit pour lui | `wiring.py` | `wire`, `bind`, `inputs`, `start`, `stop`, `release` | `wiring=` |
| Ses routes de `/api/moi` | `api.py`, ou un paquet `api/` | `routes(api)`, `COUNTERS` | `api=` |
| Sa part du direct | `live.py` | `LIVE`, une `LivePart` | `live=` |
| Ce qui se partage chez lui | `sharing.py` | `SHARING`, une `SharingPart` | `sharing=` |
| Les comptes de son canal | `accounts.py` | `ACCOUNTS`, une `AccountsPart` | `accounts=` |
| Des outils qui viennent d'ailleurs | `outside.py` | `OUTSIDE`, une `OutsidePart` | `outside=` |
| Ses méthodes du port d'entrée, les bulles de ses messages | `port.py` | `PORT`, une `PortPart` | `port=` |
| Ses pages de console, sa sorte de ressource dans Réglages › Droits | `console/` | `CONSOLE`, une `ConsolePart` | `console=` |
| Sa commande | `cli.py` | `add(sub)` | `cli=` |
| Sa part de l'aperçu de la console | `preview.py` | `preview(live, now, people)`, asynchrone s'il écrit au journal | `preview=` |
| Sa destination, son lien de menu, sa ligne de plugins, ses noms en français | | | `destination=`, `menu=`, `plugins=`, `labels=` |

- Ses réglages n'écrivent que par la porte (`_get`, `_put`). Un champ secret se scelle par `_sealed` et se rouvre
  par `_opened`, jamais à la main.
- Sa part de console dit ce qu'il inscrit dans les pages que plusieurs domaines nourrissent : ses fiches, ses
  onglets dessinés, ses rubriques de réglages, sa part de la file « À valider », ses onglets de la fiche d'une
  personne, sa sorte de droits.

## Les autres modules d'un domaine

Le cadre ne lit que ses parts, et ses parts importent le reste. Chaque sorte a son nom.

| Sorte | Son nom |
|---|---|
| Une porte HTTP : ce que le transport web appelle, avec sa clé et sa cadence | `desk.py` |
| Le port par lequel un plugin ou un adaptateur écrit les réglages du domaine | `store.py` |
| Les routes qui règlent un compte depuis l'espace d'une personne | `account_settings.py` |
| Ce qu'une personne voit et peut faire du domaine : la base de son API, de ses partages et du direct | `reach.py` |
| Un pont : ce qu'`app` lit chez une faculté ou un plugin pour qui ne peut pas l'importer | d'après ce qu'il lit (`app/domains/agenda/her.py`) |
| Un point MCP que sert le serveur | `<quoi>_mcp.py` |
| Un téléchargement pour un client | d'après ce qu'il sert (`app/domains/teams/extension.py` ; un dossier du dépôt servi en zip : `app/extension.py`) |
| Les données fictives de l'aperçu | `preview.py` |

## En ajouter un

Les gardes exigent presque tout ce qui suit ; ce qu'elles ne voient pas est dit à la fin.

1. **Ses couches du dessous d'abord** (`docs/moteur/ecrire-une-faculte.md`), puis `app/domains/<nom>/__init__.py` :
   sa fiche, et son nom dans `DOMAINS` (`app/domains/__init__.py`), à la place où le cadre doit le parcourir (un
   domaine lit ce qu'un autre a câblé avant lui), et avant `projects`, qui reste la dernière.
2. **Ses paquets hors d'`app`** dans `PACKAGES` de `tests/architecture/test_frame_names_no_domain.py` : c'est ce que
   le cadre n'a pas le droit de nommer. Un paquet de `faculties/`, `plugins/`, `adapters/`, `contracts/` ou
   `ports/` qui n'est ni là ni au cadre (`FRAME_OWNED`, avec sa raison) fait échouer la garde.
3. **Ses parts**, une par module, chacune sous son nom convenu. Un module qui n'est pas une part prend le nom de sa
   sorte (plus haut).
4. **Sa place dans les listes où l'ordre se voit**, que le cadre garde en noms : la carte et le menu de la console
   (`app/console.py`, `app/console_menu.py`), la page des plugins (`app/settings_sections/plugins.py`), les sortes
   de partage (`app/me/sharing.py`), les canaux (`app/me/accounts.py`), ce qui vient d'ailleurs
   (`app/me/outside.py`), les sous-onglets de Réglages › Droits (`app/handmade/rights.py`), les familles de
   Réglages › Paramètres avancés (`app/console.py`), et sa commande si elle doit suivre `llm`
   (`app/cli/models.py`). Chaque nom d'une de ces listes doit avoir sa part ; un nom que deux fiches disent est
   refusé au démarrage, en nommant les deux.
5. **Les gabarits et les feuilles de sa console** dans les dossiers `templates/handmade` et `static/handmade` de
   sa `console/`. Un même nom n'existe que dans un dossier ; ce que plusieurs domaines utilisent reste dans
   l'inspecteur.
6. **Sa doc** : ses pages dans `docs/console-carte.md`, ses routes dans `docs/protocole-moi.md`, sa commande dans
   `docs/moteur/commandes.md` ; un port neuf dans `tests/architecture/test_ports_declared.py` ; chez les clients,
   son écran et sa page de réglages dans son dossier.
7. **S'il change ce que montrent les écrans de tous les jours** : son sujet du direct dans `ports/changes.py` (le
   contrat de la trame `changed`), dans `docs/protocole-moi.md` (§ 2 bis), et chez chaque client ce qu'il fait
   relire. S'il tient une base à côté du journal qui dit ses écritures, sa classe et sa porte d'écriture dans
   `STORES` de `tests/architecture/test_changes_signalled.py`.
8. **S'il garde un secret** (ADR 0311) : il le scelle par les aides de sa `SettingsPart`, et ne le laisse sortir de
   son adaptateur que par une référence, jamais dans un événement, un fait, un outil ou une section du prompt. Ce
   qu'une de ses capacités rapporte du dehors se range à part, dans un magasin d'octets à lui (`ports/shares.py`,
   `adapters/shares/` : ouvert par son câblage, déclaré par sa `Place`), et seul un résumé borné va au journal. Ce
   que ses réglages donnent à ses plugins (`inputs`) ne porte aucun champ scellé : il range un secret repérable
   dans `tests/architecture/test_secrets_stay_out_of_the_journal.py`.
9. **Ce que le serveur doit encore apprendre.** Un port du noyau (`w.ports`) et une route (`w.routes`) se posent
   sans toucher au cadre. Une clé neuve dans `w.me`, `w.web` ou `w.inspector` demande un paramètre de plus à ce qui
   les reçoit : ces trois-là ont une liste fermée.
10. **S'il a des droits par ressource** (un agenda, un secret d'un coffre ; ADR 0316) : le moteur est commun
    (`vocab/access.py`, `vocab/canals.py`, `vocab/rights.py`), la sorte est à lui. Son type de ligne va dans son
    contrat, avec le nom de sa sorte (`contracts/agenda.py`). Son calcul va dans son plugin ou sa faculté
    (`plugins/agenda/rights.py`). Ses tableaux réglés vont dans ses réglages : sa `SettingsPart` les rend par
    `access_tables()`, et on les lit par `Rights.sort(…)`. Rien de cela ne retouche `vocab/access.py`,
    `vocab/rights.py` ni `app/settings.py`. Ce que plusieurs propriétaires lisent reste dans `vocab` ; une
    ressource qui garde ses lignes au journal les y garde (un projet).
11. **S'il se connecte à un compte Microsoft ou Google** (ADR 0318) : il prend le moteur du cadre
    (`adapters/signin/`), jamais celui d'un autre domaine, et lui donne par une fabrique de son adaptateur ce qui
    est à lui : sa portée, ses mots. Il garde ses jetons scellés dans ses réglages. L'application par laquelle il
    entre est celle de l'instance (`app/connections.py`).

## Ce que la garde ne voit pas

Elle lit les imports. Un domaine nommé par une chaîne lui échappe (`settings.named("mail")`, un `kind == "mail"`,
une clé d'audit). Avant d'en écrire une, chercher la part qui le dirait.

## Ce qui reste au centre, exprès

- La liste des facultés, les lots d'outils et l'ordre du prompt (`app/composition.py`) ; les ordres du point 4 ; les
  sujets du direct (`ports/changes.py`).
- La vie fictive de l'aperçu (`app/preview/__init__.py`) : un domaine neuf y ajoute sa part par `preview=`.
- Les deux vues d'Outils › Venus d'ailleurs (`app/handmade/tabs/tools.py`) : la page est dessinée pour ces deux
  tableaux, une troisième sorte demanderait de la redessiner.
- Les canaux de la matrice de l'écran Outils (`app/me/rights.py`) : un canal neuf est un changement du moteur des
  droits.
- Les bases des apps forgées dans une archive (`app/backup.py`) : une base par app, qu'une `Base` de fiche ne sait
  pas dire.
