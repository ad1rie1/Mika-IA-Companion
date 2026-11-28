# L'écran Téléphone : tes messages et ta position, vus par Mika

Une rubrique du tiroir, deux onglets : Messages (ce que l'application a lu dans WhatsApp, Messenger et Messages, et
les réponses qu'elle y propose) et Position. Sur le téléphone, on peut **répondre d'ici**, ce que le web ne peut pas.
Les réglages qui nourrissent l'écran, et comment part une réponse : `docs/position-et-messages.md`.

| | |
|---|---|
| Code | `app/src/main/java/fr/qwartz/mika/ui/phone/` : `PhoneScreen.kt` (les onglets, la liste), `PhoneThreadScreen.kt` et `PhoneThreadViewModel.kt` (un fil), `PhonePositionTab.kt` et `PositionPlan.kt`, `PhonesPage.kt` (Paramètres › Téléphones) |
| Données | `app/src/main/java/fr/qwartz/mika/data/moi/phone/` (`PhoneMoiApi`, `PhoneRules`) ; les gestes d'ici : `PhoneDraftNotifier` (`service/`) |
| Protocole | `backend/docs/protocole-moi/telephone.md` (§ 5) |
| Le web | `frontend/Web/docs/telephone.md` |
| Décisions | 0120, 0233, 0235 |

## Les règles à ne pas casser

- **Pas de choix d'un téléphone ni d'onglet Notifications** (ADR 0233) : le serveur ne dit pas lequel a reçu quoi, et
  l'application ne lit que les messageries. Sous le titre, l'état de tes téléphones mène à Paramètres › Téléphones.
- **Répondre d'ici passe par l'action « Répondre » de la notification de l'appli** (le geste vaut accord, ADR 0120),
  seulement si elle répond bien au fil montré ; sinon le texte est copié et l'appli s'ouvre. La ligne sous le champ
  dit lequel des deux, et à qui (en rouge quand l'action ne répond pas à ce fil).
- **Une proposition ne se décide d'ici que si ce téléphone l'a reçue** et qu'elle attend encore. Réglée, le champ ne
  la garde pas : inchangée, elle s'en va ; retouchée, elle reste et partira comme ton message. Si elle n'attend plus
  quand tu envoies ta version, rien ne part tout seul.
- **Un geste parti va au bout** même si l'écran se ferme ; son sort ne se dit que sur l'écran où il a commencé.

## Messages et Position

- Messages (`Route.Phone("messages")`) : la conversation la plus récente d'abord, en rose sa réponse en chemin ;
  « Mika propose une réponse » en bandeau quand l'une attend ton geste (`counts.phone`). Vide, l'écran dit pourquoi
  (un compte qui n'est pas une de ses propriétaires, « Lui montrer mes messages » coupé, rien encore).
- Un fil (`Route.PhoneThread`) : ses propositions en carte rose à leur place ; Ignorer · Écrire autre chose (elle
  passe dans le champ) · Envoyer ; ton propre texte. Ce que tu tapes survit par conversation, le temps que l'app reste
  ouverte.
- Position : la vraie carte quand le serveur en sert une qui la couvre (dans la page qui défile, le doigt reste à la
  carte), sinon le plan dessiné, à l'échelle, sans rue inventée (`docs/carte-maplibre.md`) ; si Mika l'a regardée,
  d'après ses bulles 📍 du chat ; l'interrupteur « Lui dire où je suis », le même que dans Paramètres.

## Ce qui diffère du web

- Comme le web pour la liste, les fils et la position : `frontend/Web/docs/telephone.md`.
- Propre au téléphone : répondre d'ici, par la notification gardée ou le texte copié.
- Pas de ✦ « Préremplir » (le serveur n'a pas cette route pour le téléphone), pas de compteur de non-lus (l'API ne
  les dit pas).
