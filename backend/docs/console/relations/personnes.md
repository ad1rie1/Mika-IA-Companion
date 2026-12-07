# La console : Personnes

Les gens qu'elle connaît et ce qui les lie : la destination Personnes et ses quatre onglets, la fiche d'une personne
qui lui parle, la fiche d'un contact qu'elle connaît de loin.

| | |
|---|---|
| Adresses | `/admin/personnes` (Vue d'ensemble), `/admin/personnes/<onglet>` ; `/admin/fiche/person/<clé>`, `/admin/fiche/contact/contact:<n°>` |
| Dessin | `app/handmade/tabs/people.py` (Vue d'ensemble, Liens, Présents) ; l'Annuaire `app/domains/contacts/console/tabs.py` sur `directory.py` ; la fiche d'une personne `app/handmade/person/` et les parts des domaines (`PersonPart`) ; la fiche d'un contact `app/domains/contacts/console/subject.py` |
| Moteur | `docs/moteur/facultes/identity.md`, `docs/moteur/facultes/social.md`, `docs/moteur/facultes/presence.md`, `docs/moteur/plugins/contacts.md` |
| Décisions | 0106, 0179, 0185, 0186, 0188, 0192, 0204, 0205, 0210, 0241, 0298, 0310, 0329, 0357 |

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
  est là, qui lui manque ; une recherche, un filtre de proximité.
- **Annuaire** (`personnes`, ADR 0298) : tous ceux qu'elle connaît, qui lui parle (`identity`) ou de loin (le port
  `contacts`), personnes et organisations — ce qui l'identifie, d'où elle la connaît, de qui c'est le contact. Ses
  filtres à lui : « Qui » en bouton à choix, une recherche, des puces « Contacts de… ».
- **Liens** (`liens`) : les liens par proximité, le rythme, le silence. **Présents** (`presents`) : qui est là et par
  où.
- Dans la console en MCP, on cherche quelqu'un par `identity/annuaire` ou `transcript/conversations`, un contact par la
  recherche des fiches (`contact`).

## La fiche d'une personne (`app/handmade/person/`)

- **Vue d'ensemble** : ce qu'elle ressent envers elle, leur histoire, ce qu'elle sait d'elle, ce qui reste en suspens ;
  ce qu'elle résume (Synthèse, Lien, Ce qu'elle devine, Affect, Pensées) est sous « Le détail ». Son entourage
  (ADR 0357) se lit dans le graphe durable des liens, par toutes ses clés du registre et dans les deux sens, tant que
  sa mémoire tient la croyance d'où vient le lien ; qui est à l'autre bout se lit par le registre aussi. La carte
  (ADR 0358), en pleine largeur sous les deux colonnes, a une entrée par croyance qui dit un lien : en tête qui la
  phrase relie à la personne et la sorte du lien, dessous ses mots, tous ceux qui l'ont dite et où la lire ;
  famille et couple d'abord, puis le dernier dit, douze entrées au plus. Une croyance qui s'y montre ne se répète
  pas dans « Ce qu'elle croit ».
- **Échanges** (`app/handmade/exchanges.py`, ADR 0241) : une conversation à la fois, la leur ou un fil de travail du
  mode pro (`?travail=<fil>`).
- **Fichiers** (`app/handmade/person/files.py`, ADR 0179) : ce qu'elle a reçu d'elle (ADR 0106) et ce qu'elle lui a
  envoyé, « Retirer » (ADR 0205).
- **Ce qui l'identifie**, **Contacts** (`app/domains/contacts/console/person.py`) : ses moyens de communication, puis
  les identifiants des fiches de l'annuaire reliées (« Détacher ») ; ses contacts.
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

## La fiche d'un contact (`app/domains/contacts/console/subject.py`, ADR 0298)

- Une personne qu'elle connaît de loin, ou une organisation : où elle l'a vue, ce qu'elle en sait (« L'idée qu'elle
  s'en fait » : chaque fait, d'où il vient, sa confiance), de qui c'est le contact ; un bandeau quand un rapprochement
  attend dans la file.
- Ses gestes : « Réunir avec… » une autre fiche ou la personne qui lui parle (`contacts.reunir`), « Délier de la
  personne » (`contacts.delier`), « Détacher » un identifiant (`contacts.detacher`), « Oublier » (sous « ⋯ ») et
  « Oublier » un fait.
- Ses onglets : Personnes (une organisation), Ce qui l'identifie, Ce qu'elle en sait, Où elle la voit.
- Une fiche faite seulement de clés de sa mémoire se relie par l'identité (ADR 0355) : « Réunir avec… » une
  personne (ou un rapprochement accepté avec sa fiche) mène, pour un nom raconté, à la fiche de la personne, « C'est
  la personne dont on lui a parlé » pré-rempli ; pour un expéditeur du téléphone dont sa mémoire garde quelque
  chose, à sa fiche à lui (« C'est la même personne que… »).
- « Délier de la personne », sur une fiche que l'identité relie (elle range une de ses clés sous cette personne),
  mène à la fiche de la personne : « Détacher un nom » les sépare, l'annuaire suit.
