# La console : Personnes

Les gens qu'elle connaît et ce qui les lie : la destination Personnes et ses quatre onglets, la fiche d'une personne
qui lui parle, la fiche d'un contact qu'elle connaît de loin — et celle d'une personne qu'elle connaît seulement, qui
est sa page.

| | |
|---|---|
| Adresses | `/admin/personnes` (Vue d'ensemble), `/admin/personnes/<onglet>` ; `/admin/fiche/person/<clé>`, `/admin/fiche/contact/contact:<n°>` |
| Dessin | `app/handmade/tabs/people.py` (Vue d'ensemble, Liens, Présents) ; l'Annuaire `app/domains/contacts/console/tabs.py` sur `directory.py` ; la fiche d'une personne `app/handmade/person/` et les parts des domaines (`PersonPart`) ; la fiche d'un contact `app/domains/contacts/console/subject.py` (`known_fiche.py` : une personne connue) |
| Moteur | `docs/moteur/facultes/identity.md`, `docs/moteur/facultes/social.md`, `docs/moteur/facultes/presence.md`, `docs/moteur/plugins/contacts.md` |
| Décisions | 0106, 0179, 0185, 0186, 0188, 0192, 0204, 0205, 0210, 0241, 0298, 0310, 0329, 0357, 0358, 0359, 0361, 0363 |

## Les règles à ne pas casser

- **La Vue d'ensemble est la page d'entrée**, dessinée à part et premier onglet (`Destination.lead`).
- **Une personne ne paraît qu'une fois** : une fiche de l'annuaire reliée à quelqu'un qui lui parle s'y fond. Les
  identifiants de l'annuaire restent les siens : jamais des moyens de communication.
- **Un onglet de la fiche qu'un seul domaine nourrit** (agendas, voyages et position, téléphone, ce qui l'identifie et
  ses contacts, projets, services) est dessiné et compté par la part de ce domaine (`PersonPart`, ADR 0310).
- **Oublier un contact** atteint aussi ce que Teams et le courrier gardaient de lui, jamais ce qui est à la personne qui
  lui parle et à qui il est relié. Un fait oublié (`contacts.oublier_fait`) ne se réapprend pas, même reformulé.
- **Sur une fiche, on retire, on ne donne pas** : un partage se retire, un voyage se supprime, rien ne s'y modifie.
  Ces gestes sont confirmés et audités.

## Les onglets de Personnes

- **Vue d'ensemble** : une carte par personne (ce qu'elle est pour elle, ce qu'elle ressent, ce qu'elle en sait), qui
  est là, qui lui manque, son cœur (de qui elle est amoureuse, depuis quand) ; une recherche, un filtre de proximité.
- **Annuaire** (`personnes`, ADR 0298) : tous ceux qu'elle connaît, qui lui parle (`identity`) ou de loin (le port
  `contacts`), personnes et organisations — ce qui l'identifie, d'où elle la connaît, de qui c'est le contact. Ses
  filtres à lui : « Qui » en bouton à choix, une recherche, des puces « Contacts de… ».
- **Liens** (`liens`) : les liens par proximité, ce qu'elle ressent pour chacun (l'attachement, l'amour, la chaleur),
  le rythme, le silence ; de qui elle est amoureuse dans la bande de chiffres. **Présents** (`presents`) : qui est là et
  par où.
- **L'amour** (ADR 0363) ne se lit que dans la console : « amoureuse » en étiquette (la carte, Liens, l'en-tête de sa
  fiche), sa jauge et son seuil là seulement où son tempérament le laisse naître, en rouge — à part du rose de la
  tendresse et de l'attachement. Ni l'API par personne ni les clients ne le servent.
- Dans la console en MCP, on cherche quelqu'un par `identity/annuaire` ou `transcript/conversations`, un contact par la
  recherche des fiches (`contact`).

## La fiche d'une personne (`app/handmade/person/`)

- Sous **Leur histoire → Son regard sur leur lien**, les échanges cités se déplient. Quand une initiative
  a changé de sujet sous leur influence, un lien mène à son démarrage et les passages qui ont pesé sont
  signalés. Ce repère concerne la dernière décision liée à l’impression encore actuelle. La livraison et
  ce qui a réellement été dit se vérifient séparément (ADR 0445).

- **Vue d'ensemble** : ce qu'elle ressent envers elle, leur histoire, ce qu'elle sait d'elle, ce qui reste en suspens ;
  ce qu'elle résume (Synthèse, Lien, Ce qu'elle devine, Affect, Pensées) est sous « Le détail ». Son entourage
  (ADR 0357) se lit dans le graphe durable des liens, par toutes ses clés du registre et dans les deux sens, tant que
  sa mémoire tient la croyance d'où vient le lien ; qui est à l'autre bout se lit par le registre aussi. La carte
  (ADR 0358), en pleine largeur sous les deux colonnes, a une entrée par croyance qui dit un lien : en tête qui la
  phrase relie à la personne et la sorte du lien, dessous ses mots, tous ceux qui l'ont dite et où la lire ;
  famille et couple d'abord, puis le dernier dit, douze entrées au plus. Une croyance qui s'y montre ne se répète
  pas dans « Ce qu'elle croit ».
- **Ce qui revient** (ADR 0377) : dans « Ce qu'elle sait », sous ce que la personne dit de soi, seulement s'il y en a.
  Chaque tendance de sa fiche dit combien de notes la montrent et sur quels jours ; repliées, ces notes, leur jour
  vécu et le lien vers l'événement où chacune est née. La lecture (`knowledge.recurring`) relit les notes : une
  tendance dont il ne reste plus deux notes de deux jours, tenues et non secrètes, ne se montre pas.
- **Ce qu'elle en pense** (ADR 0361) : ses avis sur la personne, sous le ressenti, seulement s'il y en a ; jamais dans
  « Ce qu'elle sait ». Un avis se dit par son degré, préliminaire ou forgé, jamais « secret » (ce n'est pas un silence
  qu'on lui a demandé) : de quoi il est né (« ce qu'en dit » qui l'a fait naître, ou leurs conversations), « dit à »
  qui quand une de ses répliques est parmi ses sources (lu au fil), sinon « pensé, jamais dit », sa sensibilité, sa
  réserve s'il l'a vécu mal (à l'essai : la règle du rappel, `recall.wary`, son ressenti lu au grand livre), la
  version qu'il a remplacée (lue au grand livre de sa mémoire). La fiche de l'annuaire d'une personne qu'elle connaît
  seulement les montre pareil (`app/handmade/person/knowledge.py`, `templates/handmade/person/_views.html`).
- **Échanges** (`app/handmade/exchanges.py`, ADR 0241) : une conversation à la fois, la leur ou un fil de travail du
  mode pro (`?travail=<fil>`).
- **Fichiers** (`app/handmade/person/files.py`, ADR 0179) : ce qu'elle a reçu d'elle (ADR 0106) et ce qu'elle lui a
  envoyé, « Retirer » (ADR 0205).
- **Ce qui l'identifie**, **Contacts** (`app/domains/contacts/console/person.py`) : ses moyens de communication, puis
  les identifiants des fiches de l'annuaire reliées (« Détacher » : par l'identité pour une clé de sa mémoire qu'elle
  relie, ADR 0359) ; ses contacts.
- **Comptes** (ADR 0185, 0186, 0192) : ses boîtes, ses comptes Teams, les services qu'elle a branchés
  (`app/domains/tools/console/person.py`), ses partages (ADR 0188 ; « Retirer », le geste de Réglages › Droits ›
  Partages). Seulement si elle en a ; sinon Teams est un onglet à lui.
- **Agendas** (`app/domains/agenda/console/person.py`), **Voyages** et **Sa position**
  (`app/domains/maps/console/person.py`, ADR 0204), **Son téléphone** (`app/domains/phone/console/person.py`),
  **Projets** (`app/domains/projects/console/person.py`) : seulement si elle en a. Un voyage : son GPX
  (`/admin/voyages/<id>/gpx`, dans la borne des trajets de l'opérateur) et « Supprimer » (`trips.supprimer`).
- **Coffre** (`app/domains/vault/console/person.py`, ADR 0329), pour qui a un compte : son coffre par catégorie et ce
  que Mika peut faire de chacune, ses apps, ce que Mika en fait pour elle, ses partages dans les deux sens ;
  « Retirer » une app ou un partage. Jamais une valeur, ni un identifiant.
- **Serveurs** (`app/domains/bastion/console/person.py`, ADR 0334), pour qui a un compte : ses
  machines et ce que Mika peut y faire, celles qu'on lui partage (« Retirer »), ce que Mika fait pour elle sur 30
  jours, ses dernières sessions (« Fermer la session »). Jamais une valeur du coffre.
- Quand un de ses moyens de communication est un compte, l'en-tête le dit et mène à Réglages › Comptes et Droits.
- **Le détail · Affect** : ses chiffres envers elle en tuiles, dont l'amour (depuis quand elle est amoureuse, au-delà de
  quel seuil), puis ce que son prompt lui en dit — sur fond rouge quand elle est amoureuse.

## La fiche d'un contact (`app/domains/contacts/console/subject.py`, ADR 0298)

- Une personne qu'elle connaît de loin, ou une organisation : où elle l'a vue, ce qu'elle en sait (« L'idée qu'elle
  s'en fait » : chaque fait, d'où il vient, sa confiance), de qui c'est le contact ; un bandeau quand un rapprochement
  attend dans la file.
- Ses gestes : « Réunir avec… » une autre fiche ou la personne qui lui parle (`contacts.reunir`), « Délier de la
  personne » (`contacts.delier`), « Détacher » un identifiant (`contacts.detacher`), « Oublier » (sous « ⋯ ») et
  « Oublier » un fait.
- Ses onglets : Personnes (une organisation), Ce qui l'identifie, Ce qu'elle en sait, Où elle la voit.
- Une fiche faite seulement de clés de sa mémoire se relie par l'identité (ADR 0355) : un rapprochement accepté
  avec la fiche de quelqu'un qui lui parle mène à son panneau « C'est la même personne que… », cette personne
  choisie (`?meme=<clé>`) ; un nom raconté dont son journal ne garde rien, à la fiche de la personne, « C'est la
  personne dont on lui a parlé » pré-rempli.
- « Délier de la personne », sur une fiche que l'identité relie (elle range une de ses clés sous cette personne),
  mène à la fiche de la personne : « Détacher un nom » les sépare, l'annuaire suit.

## La fiche d'une personne qu'elle connaît seulement (`known_fiche.py`, ADR 0359)

- **Laquelle** : une fiche de personne, reliée à personne qui lui parle, qui tient une clé de sa mémoire dont le
  journal garde quelque chose (`known.py`). Sa personne du registre est la racine de sa clé la mieux rangée ; une
  clé qui mène ailleurs est « tenue à part ». Si la racine lui parle (la collecte n'est pas repassée), un bandeau le
  dit et renvoie à sa fiche, sans sa mémoire.
- **Vue d'ensemble** : « dans sa mémoire » dans l'en-tête ; son dernier avis (« son avis »), puis les trois éléments
  les plus récents de sa mémoire, sous
  toutes les clés de la racine (« sous », « montré par » qui avait le téléphone et « dit par » les autres, chacun à
  son mot, la mise en garde du téléphone) ; ses
  profils et ses faits s'il y en a ; ses clés en une ligne chacune, où elle la voit, de qui c'est le contact ; son
  entourage en pleine largeur (la carte de la fiche d'une personne).
- **Ce qui l'identifie** (`keys.py`) : une tuile par clé — qui l'a reliée et quand, « Détacher » par
  `identity.denommer` (confirmé ; ni la racine, ni une clé du téléphone qui partage son identifiant) ; ses autres
  moyens de communication comme sur la fiche d'un contact ; ses noms ; « Tenues à part », lu dans les deux sens,
  « Relier de nouveau » (`identity.reunir`) rend une clé détachée restée libre à celle dont on l'a détachée. Sur la
  fiche de quelqu'un qui lui parle, « Détacher » ne se pose que sur une clé que le registre range sous elle.
- **Ce qu'elle en sait** (`knowing.py`) : souvenirs, croyances et moments de sa vie, actifs, paginés par carte, et
  combien chacun en a dit ou montré ; « Ce qu'elle en pense », ses avis, en tête de la colonne de droite s'il y en a :
  ils comptent dans sa mémoire, jamais dans ce que chacun lui en a dit ; « Ses promesses » et « Ce qu'elle a menti », seulement s'il y en a, hors de
  ses chiffres ; puis les faits tirés de ses messages, s'il y en a. Une page relit sa personne et sa mémoire une
  fois (`known.memo`), pour tous ses crochets.
- **« C'est la même personne que… »** (`same.py`) : le panneau de la barre de titre (`Overview.panel`), à la place
  de « Réunir avec… ». Fermé, un lien (`?meme=1`) : ses candidats ne se calculent qu'ouvert. Une recherche à part
  (`meme_q`), des groupes (le même nom, qu'elle connaît de loin, qui lui parlent) ; seuls la personne choisie
  d'avance (`?meme=<clé>`) ou le premier nom presque le même sont cochés ; la recherche trouve toute personne
  qu'elle connaît, même ancienne ou tenue à part. « Ce que cela change » dit à part le cas de quelqu'un qui lui
  parle (ses noms racontés deviennent sa vie, sauf les secrets ; ce qu'un téléphone a montré reste à qui l'a montré ;
  une clé reliée d'office ne suit pas). Le bouton envoie `identity.reunir`, que la page de l'action fait confirmer.
- **« Oublier »** atteint toutes les clés de sa racine, aussi celles qu'aucune fiche ne tient ; jamais une clé de la
  fiche rangée sous une autre personne (`docs/moteur/plugins/contacts.md`, « L'oubli »).
- **La fiche de l'identité y mène** (`PersonPart.elsewhere`) : sans onglet, Mémoire et Ce qui l'identifie ; la
  Synthèse reste servie, et une clé qu'aucune fiche ne tient garde sa fiche.
