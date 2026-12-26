# Le plugin `contacts` : l'annuaire

Tous ceux qu'elle connaît, même sans leur avoir parlé : les auteurs Teams de chaque compte et les profils que
l'extension joint, les correspondants de chaque boîte, les expéditeurs du téléphone, les personnes dont on lui parle,
et les organisations. Elle en tire aussi, de ce qu'elle lit, ce qu'elle sait de chacun.

| | |
|---|---|
| Plugin | `plugins/contacts/` (`ingest.py` : la collecte ; `portrait.py` ; `matching.py` : le juge ; `tools.py` ; `inspect.py`) |
| Port | `ports/contacts.py` (`ContactsPort`, `visible_sources`, `OPAQUE_KINDS`) |
| Adaptateur | `adapters/contacts/` (`contacts.db`) |
| Domaine | `app/domains/contacts/` (`api.py` : l'API par personne ; `console/` : ses pages dessinées) |
| Protocole | `docs/protocole-moi.md` (§ 12) ; la console : `docs/console-carte.md` |
| Décisions | 0298, 0303, 0304, 0345, 0351, 0355, 0356, 0357, 0359, 0400 |

## Les règles à ne pas casser

- **Le monde, pas sa vie.** Les contacts vivent dans `contacts.db`, hors du journal ; rien ne s'écrit au journal.
  Une personne connue de loin n'est pas une interlocutrice : ni lien, ni initiative, ni droits.
- **L'annuaire n'est pas un registre de personnes** (ADR 0351) : c'est l'identité qui dit qui est qui
  (`docs/moteur/facultes/identity.md`), et sa mémoire qui sait quelque chose de quelqu'un qu'on lui a raconté ou
  qu'un téléphone lui a montré. L'annuaire montre ce que les sources donnent et se reconstruit. Ses portraits
  restent ici : ce que Teams et le courrier montrent n'est pas à son journal.
- **Réunir sur preuve** : le même identifiant est le même contact, jamais un même nom seul. Un identifiant Teams se
  range et se compare sous sa forme canonique (`ports.teams.person_key`, ADR 0304). Deux contacts reliés à la même
  personne de l'identité n'en font qu'un (ADR 0345).
- **L'annuaire suit l'identité** (ADR 0355) : pour les clés de sa mémoire (un nom raconté, un expéditeur du
  téléphone), il applique ce que l'identité décide, et ne relie jamais de lui-même l'une d'elles à quelqu'un qui
  lui parle. Ce qu'il réunit entre deux personnes connues, l'identité l'apprend en le relisant (`ContactsPort.held`).
  - Le registre fait foi, pas l'événement : la tranche note chaque décision telle qu'elle a été dite (à quoi, par
    qui, ce qu'il y avait avant), la collecte relit `identity.known`. Une liaison refusée ne change rien.
  - Seule une décision neuve d'un opérateur sépare, ou lève ce qu'une opératrice a tenu à part — et seulement
    entre la fiche de la clé et celle de sa cible. Une liaison d'office, une décision d'avant le premier passage,
    une clé qu'on vient de ranger ne lèvent ni ne séparent rien.
  - Vers quelqu'un qui lui parle, la fiche n'emmène que la clé : jamais la clé d'une autre personne du registre.
  - Les gestes de la console renvoient à l'identité quand elle décide : relier une fiche faite seulement de clés de
    sa mémoire à quelqu'un qui lui parle, délier une fiche que l'identité relie.
- **Ce qu'une opératrice sépare tient** : une preuve ne réunit jamais une paire écartée, et deux contacts reliés à
  deux personnes différentes de l'identité ne se réunissent jamais.
- **Elle n'est le contact de personne** : l'identifiant Teams et l'adresse de ses comptes à elle ne se rangent pas.
- **Deux sortes ne se montrent ni ne se cherchent** (`OPAQUE_KINDS`) : un expéditeur du téléphone (son empreinte) et
  un nom raconté (la clé `name:…` de sa mémoire).
- **À qui est un contact se lit à la lecture** : `visible_sources` (pur) donne les (source, compte) qu'une personne
  voit. Une page ou une fiche lue pour elle (`visible=`) ne dit que ce que ses vues visibles disent, recherche
  comprise, et jamais de qui d'autre c'est le contact.
- **L'oubli tient** : un identifiant oublié garde son empreinte et l'instant de l'oubli ; ce qui le revoit daté
  d'avant ne le ramène pas.

## D'où ils viennent (`contacts.ingest`)

- Des ports `teams` (`people_since`) et `mail` (`correspondents_since`), par lots bornés, chaque lot rangé avec son
  curseur dans la même écriture ; peu après un message ou un mail remarqué, et sinon à un rythme lent.
- Un compte supprimé des réglages emporte ce qu'il avait apporté (`drop_source`).
- **Les profils Teams** (`from_profile`) : le poste et le service vont à la vue de l'identifiant Teams ; l'e-mail est
  une preuve qui réunit le contact du courrier et celui de Teams ; un numéro rejoint la fiche, sauf déjà à
  quelqu'un d'autre (un standard). Un profil est daté par le dernier message de sa personne, jamais par sa
  réception : un historique rechargé ne ramène personne d'oublié.
- **Le téléphone** : chaque expéditeur d'un `phone.received` se range sous le compte de la personne qui l'a reçu, par
  l'empreinte de sa clé sans le nom (renommé, il reste le même). Un numéro se range en E.164 (`e164`).
- **Ce qu'on lui raconte** : la porte de sa mémoire (`contracts.memory.KNOWLEDGE`), chaque élément compté pour chaque
  personne qui le lui a confié. Un élément secret, gardé pour elle, restreint par ses sources, ou qui ne vient de
  personne, ne fait connaître personne.
- **Ce que l'identité décide** (`identity.name_bound`, lu par le registre : `identity.known`) s'applique une fois à
  la fiche de la clé, dans l'ordre des décisions (le curseur `identity.named`). Reliée à quelqu'un qui lui parle :
  la fiche lui est reliée. Reliée à une autre personne connue : leurs fiches n'en font qu'une
  (`ContactsPort.same`). Déliée : la clé quitte la fiche de ce à quoi elle était reliée, que la tranche retient
  (`ContactsState.bound`) ; une fiche que rien d'autre ne reliait se délie tout entière.
- **Une clé qu'on vient de ranger** rejoint ce que l'identité en dit déjà, sans jamais rien séparer. Seule une
  décision prise depuis le premier passage passe avant ce qu'une opératrice a tenu à part dans l'annuaire : au
  rattrapage (une mise à jour, un annuaire reconstruit), les décisions d'avant n'y touchent pas.

## Réunir, relier, les organisations

- Un même nom se propose (`suggestions`), jamais réuni seul ; `merge`, `detach`, `dismiss` sont les gestes d'une
  opératrice.
- Un domaine de courrier fait une organisation, sauf les webmails publics (`PUBLIC_DOMAINS`) et les hébergements
  partagés (`HOSTED_DOMAINS`). Une adresse générique (`generic_address`) y est rangée, jamais une personne. Deux
  organisations à domaine ne se réunissent jamais par leur nom.
- **Les organisations d'un profil Teams** : son entreprise (`COMPANY`) nomme l'organisation de son domaine tant
  qu'elle n'a pas de nom à elle ; sans domaine (un webmail), la personne va à l'organisation de ce nom ;
  l'organisation Teams du compte (`TENANT`) n'est gardée que si elle porte le nom de l'entreprise (un prestataire
  est souvent hébergé chez une autre). Un nom de connexion d'invité (`#ext#`) n'est pas une adresse.
- Lue pour quelqu'un, l'appartenance d'une personne à son organisation se prouve dans ce qu'il voit, sinon elle ne
  se dit pas.
- **Relier** : l'identifiant Teams d'un compte et l'adresse d'une boîte sont sa personne quand elle est une seule
  (`account_person`) ; jamais pour un compte à elle, jamais en défaisant un lien posé avant. Un contact relié garde
  ses identifiants : ils ne deviennent pas des moyens de communication de l'identité. Relier un contact à une
  personne qui en a déjà un les réunit comme une preuve (`ContactsPort.link`, ADR 0345), sauf une paire écartée.

## Ce qu'elle en sait : les portraits (ADR 0303)

- Le processus `contacts.portrait` (rôle `portrait`, voie de fond, quota d'abonnement respecté) relit, pour une
  personne avec qui un compte échange vraiment (des messages dans les deux sens, dans la fenêtre), ses derniers
  messages de chaque vue ; jamais rien d'avant la fenêtre, sauf si l'opératrice coche « Relire tout l'historique ».
- Des plafonds par passage et par jour bornent le coût (des paramètres du plugin).
- **Une fiche qui s'enrichit** : le modèle reçoit ce qu'elle en sait déjà dans cette vue et rend ce que les messages
  lui apprennent. Un fait qu'il ne cite pas reste : une réponse partielle n'efface rien. Après l'appel, la vue se
  relit : un fait oublié pendant l'appel ne revient pas. La réponse est relue strictement.
- Le modèle reçoit le nom que cette vue donne, jamais un nom lu dans le compte d'une autre ; un fait qui nomme une
  autre personne de l'annuaire ne se garde pas (`ContactsPort.naming`).
- Les faits (`ContactsPort.notes`) se lisent par qui voit leur vue et suivent le contact. Oublier un fait garde
  l'empreinte de ses mots (`note_print`), jamais redonnée au modèle : le même fait reformulé n'est plus gardé.
- Sa consigne : `contacts.portrait` dans `persona/voix.yaml`.
- **Sur le téléphone, presque jamais.** « Échanger » veut un message de la personne elle-même, que les notifications
  ne montrent pas (Messenger jamais, WhatsApp seulement après une réponse depuis la notification) : un contact du
  téléphone n'a en pratique pas de portrait. Ce qu'elle en sait est dans sa mémoire (`memory.relayed`), que sa fiche
  lit (ci-dessous).

## Ce que sa mémoire en garde (ADR 0351)

- **Une fiche pointe vers son identité par ses clés** (`ports.contacts.subject_aliases`) : ses noms racontés, ses
  clés d'expéditeur du téléphone, ses identifiants Teams, ses adresses. Le registre de l'identité dit la personne de
  chacune (`identity.known`) et toutes les clés de cette personne (`identity.keys`). Rien ne se recopie d'une base
  dans l'autre, et l'annuaire ne refait pas cette résolution.
- **Quand cette personne lui parle**, ses clés ne se lisent que devant ses propriétaires, comme le lien de la fiche.
- **Lue par la porte de la mémoire** (`contracts.memory.KNOWLEDGE`), chaque ligne passée par le verdict commun
  (`vocab.lineage.admits`) devant la personne en face, et dite avec ses mises en garde (`vocab.knowledge.caution`,
  la nature d'une croyance) : les mêmes que `memory_search`. Ne jamais refaire ce filtre ni ces mises en garde ici.
- **Retrouver n'est pas réunir** : une fiche que le registre range sous plusieurs personnes le dit, plutôt que de
  mêler leurs souvenirs sans prévenir.
- **Ce qui dit un lien de la personne passe d'abord** (ADR 0357), puis le plus important : les mêmes éléments, dans
  un autre ordre.
- **Deux lecteurs, une seule fonction** (`tools.remembered`) : `contacts_lookup`, devant qui l'écoute ; l'API par
  personne (ADR 0356), devant la personne seule, et seulement ce qu'elle lui a confié ou montré elle-même — un écran
  n'arbitre pas. La console montre sa mémoire sur la fiche d'une personne qu'elle connaît seulement (ADR 0359,
  ci-dessous), sans verdict : l'opératrice voit tout.

## L'outil `contacts_lookup`

- Quand elle répond, réservé à ses propriétaires, seulement en tête-à-tête avec une personne reconnue, et seulement
  ce que ses comptes à elle, son téléphone, ce qu'elle a raconté et les comptes à personne en montrent : les
  partages n'y comptent pas.
- Il donne de quoi agir : ses moyens de la joindre (jamais un identifiant Teams ni une clé du téléphone), les
  conversations Teams où elle écrit (que `teams_read` relit), ses derniers mails (pour `email_read`), chaque fait daté.
- Puis ce que sa mémoire en garde : quelques souvenirs datés, les plus importants, et combien il en reste
  (`memory_search` les retrouve). « Rien compris » ne se dit que sans fait ni souvenir.
- `email_contacts` reste : quand elle travaille seule, c'est par lui qu'elle trouve une adresse.

## Le juge des rapprochements (ADR 0304, 0400)

- Le processus `contacts.match` (rôle `match`) soumet les fiches qui pourraient être la même personne sans identifiant
  qui le prouve (`ContactsPort.likenesses`) : les suggestions, et les noms qui partagent des mots rares. Jamais deux
  fiches écartées, reliées à deux personnes différentes, ni un nom raconté face à quelqu'un qui lui parle ; et il
  ne réunit jamais à quelqu'un qui lui parle une fiche faite seulement de clés de sa mémoire (ADR 0355).
- Il voit de chaque fiche ce que l'annuaire en sait, jamais son identifiant Teams, et quelques souvenirs
  (`recalled`) : la même règle que pour présenter quelqu'un (`ingest.confided`), et rien d'une fiche reliée à
  quelqu'un qui lui parle. Sa raison n'en cite aucun (`discreet` remplace celle qui le fait). Sa réponse
  (`MATCH_SCHEMA`) est relue strictement ; sa consigne est `contacts.match` dans `persona/voix.yaml`.
- Il doute paire par paire (`peut_etre`) : une fiche douteuse n'empêche pas les autres d'être réunies, et le doute
  vaut entre les deux personnes entières. Une contradiction rend la personne incertaine : rien ne se réunit.
- Sûr de la même personne : réunies d'office (`ContactsPort.unite`), défait en détachant ses identifiants. Entre
  deux personnes qu'elle connaît seulement, l'identité les relie alors aussi, et « Détacher » défait les deux (ADR
  0355). Sûr de deux : plus proposées. Sinon, dans À valider › Rapprochements avec son avis. Sûr veut dire sans doute raisonnable,
  pas prouvé : le même nom complet peu courant dans le même entourage suffit, invités de réunion compris (ADR 0345).
- Un avis vaut sur l'empreinte des deux fiches et sur la version de la consigne (`JUDGE_RULE`, ADR 0345) : une fiche
  qui change, ou une consigne revue, se rejuge. Les appels sont plafonnés, et le juge se coupe par un paramètre
  (`matching`).
- Un avis incertain se refait aussi quand sa mémoire apprend quelque chose de l'une des deux fiches, une fois par
  jour au plus (`RETHINK`). Un prénom seul à qui il n'a trouvé personne attend cet indice hors de la file :
  `suggestions()` le tait, `suggestions(waiting=True)` le rend (`Suggestion.waits`), pour la vue de la console en
  MCP et « C'est la même personne que… ».

## L'oubli

- `contact:<id>`, `teams:<identifiant>`, `mail:<adresse>`, `phone:<empreinte>:<nom>`, `name:…` effacent le contact
  entier (une adresse générique seule : son organisation reste) ; la clé d'une personne de l'identité, ses contacts
  reliés et ce que son téléphone et ses récits avaient apporté. Une clé de sa mémoire sur une fiche qui en tient une
  autre part seule (ADR 0355).
- Oublier un contact dans la console atteint, par ses alias, ce que Teams, le courrier, le téléphone et sa mémoire
  gardaient de lui ; jamais ce qui est à une personne qui lui parle.
- La fiche d'une personne qu'elle connaît seulement (ADR 0359) oublie sa personne : `inspect.held_keys`, toutes
  les clés du registre de sa racine, aussi celles qu'aucune fiche ne tient ; de la fiche, seulement les clés qui y
  mènent (`inspect.forgets_with`). Une clé de la fiche rangée sous une autre personne survit, et la racine se choisit
  par la même règle que la page et le renvoi (`ports.contacts.shown_person`). Dans l'annuaire, une clé de sa mémoire
  sur une fiche reliée à quelqu'un qui lui parle part seule : jamais la fiche entière.
- À l'inverse, oublier une personne qui lui parle atteint l'annuaire par ses fiches reliées
  (`faculties/identity/inspect.py::directory_aliases`) : leurs identifiants Teams et leurs adresses ; une clé de sa
  mémoire, seulement si le registre la range sous cette personne.
- Une organisation qui n'existait que par une personne oubliée part avec elle.

## La console et l'API par personne

- La console (`plugins/contacts/inspect.py`) : la fiche d'un contact (sujet `contact:<n°>`, celui de son oubli) et
  les gestes audités d'une opératrice : `contacts.reunir`, `contacts.delier`, `contacts.detacher`,
  `contacts.rapprocher`, `contacts.ecarter`.
- La fiche d'une personne qu'elle connaît seulement est sa page (ADR 0359, `app/domains/contacts/console/known.py`) :
  ses gestes passent par l'identité (`identity.reunir`, `identity.denommer`), jamais par `contacts.reunir`. Sa fiche
  côté console : `docs/console/relations/personnes.md`.
- L'API (`app/domains/contacts/api.py`) lit ses contacts avec `visible=`. L'oubli se juge sur ce qu'elle voit :
  permis quand tout vient de comptes à elle (sinon 403). Si rien n'en vient d'ailleurs, c'est l'oubli de la console ;
  sinon seule sa part s'efface (`ContactsPort.drop_places`). La réponse est la même dans les deux cas.
- Un fait d'un compte à elle s'oublie un à un (l'action `contacts.oublier_fait`).
