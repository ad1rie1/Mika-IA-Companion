# L'écran Téléphone : ce que ton téléphone montre à Mika

Les conversations que l'application Android a lues dans tes notifications (WhatsApp, Messages), les réponses que Mika
y a proposées et leur sort, et ta dernière position. Ses réglages (Téléphones) s'écrivent ici et se montrent dans
Paramètres.

| | |
|---|---|
| Code | `src/screens/telephone/` : `index.ts` (l'écran), `view.ts` (le rendu ; la scène de la position, `positionScene`) ; ses réglages : `settings.ts` |
| La carte | `src/map/`, comme l'écran Carte (`docs/map.md`) |
| API | `src/api/phone.ts` |
| Protocole | `backend/docs/protocole-moi/telephone.md` (§ 5) ; le fond de carte : `backend/docs/protocole-moi/carte/fond.md` |
| Maquette | `maquette/ecrans/telephone.js` |
| Décisions | 0077, 0120, 0189, 0190, 0191, 0193, 0233 |

## Les règles à ne pas casser

- **L'écran ne montre que ce que le serveur sait** (ADR 0233) : répondre d'ici et « Préremplir avec Mika » n'ont pas
  de route (ADR 0189, 0191), le champ le dit.
- **Pas de choix d'un téléphone** tant que le serveur ne dit pas lequel a reçu quel message : la barre de titre dit
  l'état de tes téléphones et mène à Paramètres › Téléphones.
- **Pas d'onglet Notifications** tant que l'application ne lit que les messageries : il ne ferait que redire
  Messages. Une ancienne adresse `#telephone/notifications` retombe sur Messages.
- **Mika ne lit les messages du téléphone que pour ses propriétaires** : à un autre compte (`owner` de
  `GET /api/moi`), Messages le dit et mène à Position.

## Messages et Position

- Messages : les conversations lues, leurs fils, ses propositions et leur sort ; « Lui en parler dans le chat », dans
  le menu d'un fil, ouvre le chat avec une phrase qui nomme la conversation. La pastille : `counts.phone`.
- Position : sur la carte du serveur quand il en sert une qui la couvre (MapLibre se charge avec l'onglet), sinon
  sur le plan dessiné, le point et le cercle de sa précision à l'échelle, aucune rue inventée (ADR 0193).

## Les réglages (Paramètres › Téléphones, `settings.ts`, ADR 0190)

- L'application Android à télécharger, derrière la connexion, jamais par un lien public.
- Ses téléphones (les jetons de son compte), qu'elle révoque elle-même ; s'ils reçoivent les notifications
  application fermée (ADR 0077) ; ce que l'application lit aujourd'hui.
