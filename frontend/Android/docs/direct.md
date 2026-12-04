# Le direct : les écrans qui se relisent

Ce qui change ce que montrent les écrans (un mail, un message Teams, une étape de « elle s'y met », un projet, un
voyage, tes réglages…) est poussé par le serveur sur la socket du chat, en une trame `changed` qui dit **quoi** a
changé, jamais le contenu : l'écran relit la route qu'il montre (ADR 0308).

| | |
|---|---|
| Le service | `app/src/main/java/fr/qwartz/mika/data/moi/Live.kt` (un pour l'app, `AppGraph.live`) ; la connexion lui passe chaque trame (`ConnectionManager`) |
| Ce que chaque écran relit | `app/src/main/java/fr/qwartz/mika/data/moi/LiveRules.kt` (pur) ; les apps de la Forge : `AppsLive` (`app/src/main/java/fr/qwartz/mika/data/moi/apps/AppsRules.kt`) |
| Un écran face au direct | `app/src/main/java/fr/qwartz/mika/ui/shell/FollowLive.kt` ; dans Projets, `OnResume` |
| Protocole | `backend/docs/protocole-moi.md` § 2 bis (les sujets, leurs clés) ; la trame : `backend/docs/protocole-chat/serveur/etat.md` |
| Décisions | 0308 |

## Les règles à ne pas casser

- **Rien ne se relit à intervalles.** `TimedLoopsTest` liste chaque boucle qui attend avec sa raison et son nombre,
  et refuse toute autre (une fonction qui attend puis se rappelle comprise ; ni `ticker`, ni `Timer`, ni
  `postDelayed`). Restent les affichages d'ici (le chrono, « il y a 3 min »), le battement de la socket, les pauses de
  frappe, et les attentes que le serveur ne pousse pas (la connexion Microsoft d'une boîte, l'hôte du code après un
  geste, les notes préchargées d'« Autour de moi »).
- **Un écran qui montre un âge prend son heure de `rememberNow`**, jamais d'une lecture figée de l'horloge.
- **Rien n'est rattrapé** : à chaque ouverture de la socket, la première comprise, tout écran abonné relit ce qu'il
  montre. Un écran composé avant une ouverture mais abonné après relit à son abonnement (`Live.opens`).
- **La lecture est tolérante** (`FrameCodec`) : un sujet inconnu se tait ; une clé inconnue ou une liste vide valent
  tout le domaine.
- **Une rafale ne fait pas dix lectures** : un signal à la fois, jusqu'au bout de sa lecture ; ce qui arrive pendant
  ce temps se réunit pour la suivante.

## Les écrans

- Un écran suit le direct tant qu'il est montré, et s'abonne avant de relire. Au second plan il ne suit rien ; à son
  retour (l'app au premier plan, l'écran du dessus refermé), il se relit une fois. Les pastilles suivent `me`.
- `LiveRules` décide ce que chacun relit : la page de Mail si elle montre une boîte nommée, le mail ou le fil ouvert
  s'il est nommé, la fiche d'un projet par son numéro, une entrée du coffre par le sien (`coffre`), une machine par le sien (`serveurs`)…
- **Rien ne se casse sous les doigts** : la liste ne repasse pas en chargement ; ce que tu tapes, une sélection et le
  défilement restent ; un formulaire de Paramètres ne se relit pas sous ta saisie.
- **Ce qui n'est plus à toi** (une boîte, un compte Teams, un projet retiré ou plus partagé) ramène à la liste au lieu
  de dire « introuvable ».
