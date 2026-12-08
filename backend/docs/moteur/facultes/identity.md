# La faculté `identity` : qui est qui

Le seul registre des personnes (ADR 0351) : celles qui lui parlent, avec leurs moyens de communication (*handles*),
la confiance de leur transport, ce que chacun dit être, les preuves et les liaisons d'une adresse à une personne ;
celles qu'elle connaît seulement ; et la divulgation : ce qu'elle peut dire à qui l'écoute.

| | |
|---|---|
| Faculté | `faculties/identity/` (le recoupement : `corroboration.py`) |
| Contrat | `contracts/identity.py` (dont `resolvers`, que toute faculté lit) |
| Divulgation | `vocab/privacy.py` (`Disclosure`), `kernel/frame.py` (`Audience`) |
| Outils | `identity_whoami_with`, `identity_doubt`, `identity_forget_binding` |
| Décisions | 0012, 0035, 0048, 0075, 0091, 0092, 0345, 0351, 0355 |

## Les règles à ne pas casser

- **Dans le doute, tout se ferme** : une panne de résolution donne l'audience fermée.
- **La propriété se juge sur l'adresse qui parle** (`identity.speaks_as_owner`), jamais en salon public.
- **Une liaison par recoupement demande deux preuves sur deux messages**, et le fil des autres adresses de la personne
  (`identity.thread`) reste fermé tant qu'un opérateur ne l'a pas confirmée. Ses outils ne peuvent que douter d'une
  liaison ou l'oublier, jamais faire monter la confiance.
- **Un nom ne se devine pas** : un nom dont on lui a parlé (`name:alice`) ne se relie à une personne que par un
  opérateur. La seule personne connue de ce nom est seulement présumée (`identity.presumed`) : la mention sert à y
  penser, avec son doute, jamais à la traiter comme elle.

## Toute personne qu'elle connaît (ADR 0351)

- **Deux états, jamais confondus.** Une personne **lui parle** (des adresses, des droits, un lien, des initiatives)
  ou elle est seulement **connue** : sa mémoire en retient quelque chose, sous une clé à elle (`name:…`, un nom dont
  on lui a parlé ; `phone:…`, un expéditeur du téléphone de quelqu'un). Une personne connue n'a jamais d'adresse :
  aucune ne se relie à elle, elle n'est ni joignable, ni propriétaire, ni l'interlocutrice.
- **Elle existe dès que sa mémoire en parle** : rien ne la crée, rien ne la tient à jour. Sa page est sa fiche de
  l'annuaire quand une fiche la tient (ADR 0359) : la fiche de sa clé y mène (vue d'ensemble, mémoire, ce qui
  l'identifie), seule sa Synthèse reste ici ; sans fiche (un nom confié en secret), la fiche de sa clé reste la sienne.
- **Les clés de sa mémoire sont des alias.** Un opérateur en relie une à une personne (`identity.name_bound`) : à
  quelqu'un qui lui parle (« C'est la personne dont on lui a parlé », sur sa fiche) ou à une autre personne connue
  (« C'est la même personne que… », sur sa page). Aucun souvenir n'est réécrit. Une clé se détache là où est la page
  de sa personne : « Détacher » dans « Ce qui l'identifie » de sa fiche de l'annuaire, sinon « Détacher un nom » sur
  sa fiche (`inspect.detach_where`) ; ses phrases la nomment comme l'annuaire l'écrit, jamais par la forme repliée
  de sa clé.
- **Une liaison se garde comme elle a été dite** et se lit de proche en proche (une clé, ce à quoi on l'a reliée,
  puis la personne de l'adresse au bout) : jamais une boucle. « Détacher un nom » n'emporte que la clé et ce qui lui
  était relié. Deux personnes connues qu'un opérateur a détachées sont tenues à part, jusqu'à ce qu'on les réunisse : la mise à
  part se lève alors sous quelque clé de la chaîne qu'elle ait été notée.
- **Deux lectures, à ne jamais confondre.**
  - Le **registre** : `identity.known` (la personne d'une clé), `identity.keys` (sa clé, ses adresses, tous ses
    alias). Il sert à retrouver, montrer, compter et oublier ; personne ne refait cette liste.
  - Le **verdict** : `identity.person`, ce qu'une clé vaut devant qui écoute. Une adresse est sa personne ; un nom
    raconté est la personne qui lui parle à qui il mène (ADR 0048), sinon lui-même ; une clé du téléphone reste
    toujours elle-même (ADR 0120).
- **Relier n'ouvre rien.** Ce qu'un téléphone a montré reste à qui l'a montré, et ne passe jamais pour les mots de
  l'expéditeur, même relié. Deux personnes connues réunies gardent chacune la règle de sa clé. Ce qui parle à la
  personne en face (le rappel, sa vie, « entre nous ») lit donc `contracts.identity.own_keys` : ses clés sans celles
  du téléphone. `identity.handles` reste pour ce qui tient aux adresses (la joindre, son fil, ses droits).
- **Ce que l'annuaire réunit, elle l'apprend** (ADR 0355, processus `identity.directory`). Une fiche qui tient
  les clés de deux personnes qu'elle connaît seulement les fait relier d'office (`by` : `directory`), d'une clé
  libre vers une clé de la même fiche. Jamais vers quelqu'un qui lui parle (une fiche reliée à quelqu'un ne fait
  rien relier), jamais ce qu'un opérateur a tenu à part ; le réducteur le refuse lui-même (`joinable`). Une
  opératrice qui sépare les deux fiches dans l'annuaire fait tomber la liaison faite d'office ; une fiche qui
  manque seulement ne défait rien, et une liaison d'opérateur ne tombe jamais d'office.
  - Une liaison d'office ne mène jamais à quelqu'un qui lui parle, même de proche en proche : quand un opérateur
    relie une clé à une telle personne, ce que l'annuaire avait relié d'office sous elle redevient libre (le
    réducteur), et le verdict ne suit pas un tel maillon.
  - Le passage ne relit l'annuaire en entier que s'il a été écrit (`ContactsPort.revision`) ou si le registre a
    bougé.
- La file « À valider » ne propose que des noms portés par quelqu'un qui lui parle. Une présomption (ADR 0075) n'est
  jamais un alias : elle se lit mention par mention, et une réunion ne l'ouvre ni ne la ferme.

## La divulgation et l'oubli (ADR 0092)

- La divulgation a une facette `untied_level` : ce qui se dit nommément de la vie de quelqu'un à qui n'a aucun lien
  avec lui. Toute audience réelle la précise. Ses projets et ses buts gardent la règle d'une amie.
- Une inconnue de passage (jamais reliée ni authentifiée, pas proche) silencieuse depuis un délai réglé est oubliée
  (processus `identity.expire`, `identity.expired`) : chaque faculté retire ce qu'elle gardait sous sa clé, comme à
  l'oubli d'une personne. L'oubli d'une personne emporte ce qu'on présumait d'elle.
- **Un compte qui n'existe plus n'est plus une personne** (ADR 0345) : au démarrage, le serveur confronte les comptes
  qu'elle connaît (`identity.accounts`) à ceux du système, et oublie de même (`identity.expired`) celui qui a
  disparu ; il ne porte plus son nom ni la propriété.
