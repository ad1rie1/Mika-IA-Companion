# La faculté `identity` : qui est derrière chaque adresse

Ses moyens de communication (*handles*), la confiance de leur transport, ce que chacun dit être, les preuves et les
liaisons d'une adresse à une personne ; et la divulgation : ce qu'elle peut dire à qui l'écoute.

| | |
|---|---|
| Faculté | `faculties/identity/` (le recoupement : `corroboration.py`) |
| Contrat | `contracts/identity.py` (dont `resolvers`, que toute faculté lit) |
| Divulgation | `vocab/privacy.py` (`Disclosure`), `kernel/frame.py` (`Audience`) |
| Outils | `identity_whoami_with`, `identity_doubt`, `identity_forget_binding` |
| Décisions | 0012, 0035, 0048, 0075, 0091, 0092, 0345 |

## Les règles à ne pas casser

- **Dans le doute, tout se ferme** : une panne de résolution donne l'audience fermée.
- **La propriété se juge sur l'adresse qui parle** (`identity.speaks_as_owner`), jamais en salon public.
- **Une liaison par recoupement demande deux preuves sur deux messages**, et le fil des autres adresses de la personne
  (`identity.thread`) reste fermé tant qu'un opérateur ne l'a pas confirmée. Ses outils ne peuvent que douter d'une
  liaison ou l'oublier, jamais faire monter la confiance.
- **Un nom ne se devine pas** : un nom dont on lui a parlé (`name:alice`) ne se relie à une personne que par un
  opérateur. La seule personne connue de ce nom est seulement présumée (`identity.presumed`) : la mention sert à y
  penser, avec son doute, jamais à la traiter comme elle.

## La divulgation et l'oubli (ADR 0092)

- La divulgation a une facette `untied_level` : ce qui se dit nommément de la vie de quelqu'un à qui n'a aucun lien
  avec lui. Toute audience réelle la précise. Ses projets et ses buts gardent la règle d'une amie.
- Une inconnue de passage (jamais reliée ni authentifiée, pas proche) silencieuse depuis un délai réglé est oubliée
  (processus `identity.expire`, `identity.expired`) : chaque faculté retire ce qu'elle gardait sous sa clé, comme à
  l'oubli d'une personne. L'oubli d'une personne emporte ce qu'on présumait d'elle.
- **Un compte qui n'existe plus n'est plus une personne** (ADR 0345) : au démarrage, le serveur confronte les comptes
  qu'elle connaît (`identity.accounts`) à ceux du système, et oublie de même (`identity.expired`) celui qui a
  disparu ; il ne porte plus son nom ni la propriété.
