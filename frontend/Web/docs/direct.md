# Le direct : ce qui change est poussé aux écrans

Rien ne se relit à intervalles (ADR 0308). Le serveur pousse sur `/ws` une trame `changed` qui dit quoi a changé,
jamais le contenu ; l'écran abonné relit la route qu'il montre. Les sujets, leurs clés et ce que chacun fait relire
sont au protocole ; cette fiche dit comment le client la reçoit et ce qu'un écran doit respecter.

| | |
|---|---|
| Code | `src/live/live.ts` (`parseChanged`, pur ; le service `live` : `bind`, `onChange`, `onAny`, `onResync`, `onVisible` ; `Freshness`, `OneAtATime`) |
| Les copies partagées | `shared/store.ts::followChanges`, branché avant les écrans (`main.ts`) |
| La garde | `tools/timers.test.ts` |
| Protocole | `backend/docs/protocole-moi.md`, § 2 bis (la seule source des sujets) |
| Décisions | 0306, 0308 |

## Les règles à ne pas casser

- **`live/live.ts` est le seul à lire la trame.** Il se branche sur chaque client de la connexion (une reconnexion
  après 4401 en crée un nouveau) ; un sujet inconnu se tait, une clé inconnue vaut « tout le domaine ».
- **Aucune minuterie qui relise hors de la liste** : `tools/timers.test.ts` lit `src/` par TypeScript ; tout
  `setInterval`, tout `setTimeout` qui lance une lecture ou fait attendre est nommé dans `INTERVALS` ou `TIMEOUTS`,
  avec sa raison. Une minuterie de plus, ou une exception qui ne sert plus, fait échouer la garde.
- **Ce qui y est admis** : une pause de la saisie, une lecture unique pour la palette, le trajet d'un voyage après
  tes gestes, les notes préchargées « Autour de moi », la connexion Microsoft d'une boîte (ce qu'elles attendent ne
  passe pas par le journal).
- **Rien n'est rattrapé** : à chaque ouverture de la connexion, la première comprise (l'écran lu au démarrage l'a été
  pendant la poignée de main), ce qui est affiché se relit une fois (`onResync`).
- **Un écran au second plan, ou l'onglet caché, ne relit rien** : il se marque périmé et se relit tout entier à son
  retour (`Freshness`, `onVisible`).
- **Une lecture à la fois** (`OneAtATime`) ; ce qui n'a pas changé ne se redessine pas.
- **Ce qui ne doit pas sauter sous les doigts tient** : une sélection cochée dans Mail retient la relecture de la
  liste ; la réponse commencée, une saisie et le défilement restent.

## Ce qu'un écran fait

- Il s'abonne au sujet de ce qu'il montre (`onChange`) et ne relit que si les clés le concernent (Mail :
  `screens/mail/live.ts`, pur). Paramètres, qui relit tout pour plusieurs sujets, s'abonne à eux ensemble (`onAny`) :
  une trame, une relecture.
- Une ressource qui n'est plus à toi (une boîte, un compte Teams, un projet retiré ou plus partagé) ramène à la liste
  au lieu de dire « Introuvable ».
- Les lectures que plusieurs écrans partagent (dont ta dernière position) sont dans `shared/store.ts` : un sujet
  invalide ses copies, et toutes se relisent à chaque ouverture de la connexion.
- Les âges affichés (« il y a 3 min », « relevée il y a », le dernier signe de l'extension Teams) avancent d'eux-mêmes,
  repeints d'ici sans rien relire (`shell/ages.ts`) ; Teams, Paramètres et Téléphone s'y abonnent, Projets non (son
  dessin relance ses lectures périmées).
