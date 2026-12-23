# Le plugin `email` : le courrier

Plusieurs boîtes IMAP/SMTP, chacune à quelqu'un. Elle les relève, trie chaque mail, lit, cherche, range, prépare
des réponses et envoie.

| | |
|---|---|
| Plugin | `plugins/email/` |
| Port | `ports/mail.py` (`MailPort`) |
| Adaptateur | `adapters/mail/` (IMAP/SMTP, le cache, `oauth.py`, `idle.py`) |
| Domaine | `app/domains/mail/` (réglages, console, API par personne) |
| Protocole | `docs/protocole-moi.md` (§ 3) |
| Décisions | 0027, 0037, 0106, 0132, 0147, 0153, 0166, 0168, 0171, 0172, 0175, 0185, 0214, 0238, 0240, 0243, 0247, 0248, 0249, 0266, 0302, 0308, 0318, 0335, 0339, 0365, 0366, 0374, 0384 |

## Les règles à ne pas casser

- **Une boîte est à quelqu'un.** Ses outils ne voient que les boîtes de qui est en face ; l'accord d'un envoi va
  dans le chat du propriétaire.
- **Ranger n'est pas remarquer.** Un mail rangé dans le cache attend son tri ; sa relève le lui rend une seule fois.
- **Ce qui vient d'avant n'est jamais « nouveau ».** L'historique et ce qu'une recherche ramène ne passent pas par
  `fetch_new`.
- **Jamais de suppression définitive** par ses outils.
- **L'oubli atteint le cache** : un correspondant oublié disparaît aussi de ce que l'historique ou une recherche
  ramènerait.
- **Ce que lit son tri part cité** : expéditeur et objet rendus inertes, corps en citation (`ports.preprocess`,
  ADR 0266).
- **Seul `serve` démarre le direct** (`serving=True`, `app/domains/mail/wiring.py`) : ni une commande, ni la sonde,
  ni l'aperçu.

## À qui est une boîte (ADR 0185)

- Chaque boîte a un propriétaire : toi, elle, ou une personne qui a un compte. C'est journalisé.
- Elle s'en sert avec son propriétaire, ou avec qui on la partage ; la règle est celle de `vocab/ownership.py`,
  commune à Teams.
- Ses outils ne s'offrent qu'à qui a une boîte, et ne voient que les siennes (`plugins/email/boxes.py`).

## Se connecter (ADR 0166, 0238, 0318)

- Par mot de passe, ou par un compte Microsoft : OAuth2 par code d'appareil, puis XOAUTH2 en IMAP et en SMTP
  (`adapters/mail/oauth.py`).
- La connexion à Microsoft est au cadre, pas au courrier (`adapters/signin/microsoft.py`), comme l'application
  Microsoft de l'instance (`app/connections.py`, que l'agenda partage). Une boîte peut déclarer la sienne.
- Le jeton de renouvellement est scellé dans les réglages du courrier, à part des comptes.

## Relever (ADR 0247, 0249, 0308)

- Elle ne remarque que les dossiers **relevés**, cochés dans la liste lue du serveur.
- « Tout garder en local » tient à jour tous les dossiers, sauf les indésirables et la corbeille ; le processus
  `email.keep` télécharge leur historique petit à petit, qu'elle dorme ou non.
- Le direct (`adapters/mail/idle.py`) : une connexion IMAP IDLE par boîte, même quand elle dort, hors de
  l'ordonnanceur. À chaque réveil, la boîte est rangée dans le cache et ses écrans le voient (trame `changed`).
  Sans IDLE, la boîte est rangée à intervalle court.
- Une panne se note sur la boîte et ne se journalise qu'à son changement.
- Un serveur se tient mal sans arrêter la boîte (ADR 0339) : un mail qu'il refuse de rendre est sauté, redemandé
  aux relèves suivantes, puis abandonné et compté sur son dossier ; un dossier relevé qu'il n'a plus ou qu'il refuse
  d'ouvrir porte sa panne, que la boîte dit aussi en le nommant, et le direct attend alors sur la réception. Ce qui a
  disparu du serveur (un dossier, un mail, même loin des derniers) part du cache ; un geste sur un mail qui n'y est
  plus échoue au lieu de réussir à vide.
- Les dossiers qui ne rangent que des copies (Gmail : « Tous les messages », « Important », « Suivis ») ne se
  gardent pas en entier, et rien n'en reste d'une relève à l'autre s'ils ne sont pas relevés ; la vue de tous les
  dossiers ne montre un mail qu'une fois.
- Une boîte retirée (API, console, `mika mail remove`) emporte ce que le cache gardait d'elle, même d'un envoi en
  cours ; ce qu'elle en a appris reste dans sa vie.
- Chaque mail neuf attend son tri ; sa relève éveillée (`email.poll`) le lui rend une fois, comme ce qui a été lu
  ailleurs entre-temps. Le direct dit à son journal qu'il en arrive (`email.arrived`) : la relève part aussitôt ;
  endormie, au réveil. Son rythme régulier n'est qu'un filet (ADR 0384).

## Trier (ADR 0153, 0240, 0243)

- Chaque mail est trié par le modèle (rôle `triage`) : son importance, la réponse attendue, et ce qu'il lui fait,
  jugé à sa persona. Le nombre trié par relevé est borné ; le reste attend le suivant.
- La consigne du tri dit à qui est la boîte. Un mail d'une boîte qui n'est pas à elle part en signal lu pour
  quelqu'un (`errand`) : il est annoncé à son propriétaire comme avant, et ne lui reste en tête que s'il la
  touche nettement (ADR 0366, 0384). Le signal dit aussi pour qui (`read_for`) : cette personne le sait déjà (ADR 0374).
- **L'urgence se juge à la lecture** (`urgent`) : urgent, le mail est annoncé aussitôt ; important seulement, elle en
  parle avec son prochain message, ou le soir avec ceux du jour (`gather_hour`). « Prévenir », dans les consignes d'une
  boîte, le rend important, pas urgent. Un mail dont elle a parlé en passant n'est plus à annoncer
  (`plugins/email/told.py`, `email.told`) ; dans le doute, il le reste.
- Le repli (un tri en panne) devine l'importance, jamais une urgence, une réponse attendue ni une émotion. Qui a jugé chaque
  mail est au journal.
- Les consignes de tri d'une boîte vont au tri avec ses dossiers : le modèle peut ranger le mail ou demander de
  prévenir.

## Ses outils

- **Lire** (`email_accounts`, `email_list`, `email_read`, `email_contacts`) : le cache, page par page, avec ce que
  le tri a jugé (ADR 0168) et, sur la ligne d'un mail listé, ce qu'il en a résumé (`MailNoticed.gist`, à part de
  la ligne remarquée qui le porte déjà). Un long mail se lit aussi page par page, relu sur le serveur s'il n'est
  gardé ici qu'en partie. Ses boîtes comptent les non-lus de quelques dossiers et disent combien d'autres elles ont ;
  `email_accounts` avec `folders` les nomme tous.
- **Chercher** (`email_search`) : le cache, puis le serveur pour ce qui manque, sauf pour une boîte gardée en
  entier ici. Une liste et une recherche filtrent de même les suivis, une période (des jours entiers, au fuseau où
  ses listes datent les mails) et un destinataire (« À » ou copie, chaque mot dans un même destinataire) ; le
  serveur reçoit la période un jour plus large de chaque côté, le cache retient l'heure exacte.
- **Relever** (`email_fetch`) : tout de suite ; ce qui arrive est trié aussitôt.
- **Ranger** (`email_tidy`) : lu, non lu, suivi, archivé, déplacé, corbeille. Crée le dossier au besoin
  (ADR 0248) ; les déplacements partent en un lot par boîte (ADR 0302).
- **Poser une pièce jointe sur l'établi** (`email_to_bench`, ADR 0335) : une copie, dans la famille de l'établi
  (`docs/moteur/plugins/bench.md`), pour un mail des boîtes de qui est en face.

## Écrire et envoyer (ADR 0132)

- `email_draft` écrit un brouillon, retouchable par un opérateur, puis envoyé par la capacité `email.send` : sur ton
  accord, ou seul si la règle d'envoi de chaque destinataire le permet (`plugins/email/sending.py`, sur les
  tableaux des canaux : `docs/moteur/canaux.md`).
- Ce qu'elle écrit a sa copie ; « répondre à tous » garde tout le monde, même adressé à quelqu'un d'autre
  (l'expéditeur passe en copie). Jamais de copie cachée dans ses brouillons : elle ne se garde pas ici (ADR 0214).
- Elle transfère un mail reçu (`email_draft`, `forward`) : un mail neuf, qui ne répond pas, le mail d'origine entier
  sous son texte, jamais coupé. Ses pièces jointes ne le suivent pas (ADR 0106) : le mail transféré le dit, et elle
  aussi ; pour qu'elles suivent, la personne le transfère elle-même.
- Elle donne suite à un mail parti de sa boîte (`email_draft` avec sa référence, celle de « Partis récemment ») :
  à ses destinataires, dans son fil ; ce n'est la réponse à aucun mail reçu.
- Là où une règle le dit, elle prépare des réponses d'elle-même, en tâche silencieuse, montrées en privé à qui en a
  les droits.
- Le cache garde les pièces reçues et parties (ADR 0172) ; la copie cachée n'est gardée nulle part.
- **Qui signe** (ADR 0339) : sa voix ne règle que ce qu'elle écrit. Ce qu'une personne écrit elle-même part au nom
  de la boîte (« Ton nom » dans ses réglages, sinon l'adresse seule), jamais sous le nom de Mika ; la signature, qui
  fait partie de la voix, ne s'y ajoute que si elle écrit à sa place.
- Un destinataire visible que le serveur d'envoi refuse est gardé avec l'envoi et dit : le mail part pour les
  autres, et elle sait chez qui il n'est pas arrivé. Une copie cachée refusée n'est dite qu'à qui envoie, une fois ;
  refusé par tous ses destinataires visibles, rien ne part. Une entrée qui n'est pas une adresse est refusée en la nommant, jamais
  écartée ; un champ porte au plus cent adresses, jamais coupées.
- Un mail qu'une personne écrit aux autres depuis son client (le web, la console) se dit à son attention
  (`email.wrote_elsewhere`, la forme `WroteElsewhere` : qui l'a écrit, quand ; ADR 0365), sauf depuis l'une de ses
  boîtes à elle ou s'il va à l'une d'elles. Ses brouillons n'en font pas, même repris dans une réponse (« Préremplir
  avec Mika »), et ce qui part d'un autre client ne se voit pas : « Envoyés » n'est pas relevé.

## Dans la console (ADR 0175)

- « Non lu » est celui de l'opérateur (le drapeau du serveur) ; ce qu'elle a lu ou rangé se dit à part.
- Les images distantes d'un expéditeur ne s'affichent que si l'opérateur l'a voulu.
