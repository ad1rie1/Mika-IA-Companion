# § 17. Serveurs : les relais

« Mika relaie » (ADR 0392), un programme posé sur un autre réseau, y ouvre une route pour tes machines. Un relais se
déclare, se règle, se mesure et se retire dans la console ; ici, on ne fait que le choisir pour une connexion SSH. Le
code fait foi dans `app/domains/bastion/api/relays.py` ; le programme et son protocole : `docs/moteur/relais.md`. Le
reste des serveurs : `docs/protocole-moi/serveurs.md`.

**`GET /api/moi/serveurs/relais`** → `items`, tes relais par nom : `id`, `key` (sa clé pour le code), `name`, `purpose`,
`connected`, `since` (depuis quand), `seen` (son dernier branchement, 0 : jamais), `networks` (les réseaux où il se
trouve, d'après lui), `machines` (`id`, `name` : celles qui passent par lui).

## Les règles à ne pas casser

- **À toi seul.** Un relais ne se partage pas : celui d'un autre ne se voit pas, et ne se met pas sur une machine (400).
- **Le mettre sur une machine** : `relais:<n>` dans ses `routes` (`machines/creer`, `machines/<n>/modifier`), à son
  propriétaire. Les routes valent dans leur ordre ; un relais débranché cède la place à la suivante. Un écran qui
  enregistre des routes renvoie celles qu'il ne montre pas.
- **Rien d'autre ne s'écrit d'ici**, même pour un opérateur sur le sien. Jamais une clé dans une réponse.
- Le direct (le sujet `serveurs`, sans clé) dit quand relire : un relais qui se branche, se débranche ou part.
