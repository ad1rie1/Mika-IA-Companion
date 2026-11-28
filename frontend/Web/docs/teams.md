# L'écran Teams : tes discussions, comme dans Teams

Tes discussions, lues par l'extension « Mika · Teams » ; ce que tu y écris part par elle, sous ton nom. Ce que Mika
prépare se relit dans la discussion et dans « Ses brouillons ». Ses réglages s'écrivent ici et se montrent dans
Paramètres.

| | |
|---|---|
| Code | `src/screens/teams/` : `teams.ts` (l'état, les gestes), `markup.ts`, `format.ts` ; ses réglages : `settings.ts` |
| Partagé | `shared/compose.ts` (« Corriger »), `shared/sendrules.ts`, `src/api/rights.ts` (« Comment ça part ») |
| API | `src/api/teams.ts` |
| Protocole | `backend/docs/protocole-moi/teams.md` (§ 4) ; les réglages : `backend/docs/protocole-moi/parametres.md` |
| L'extension | `frontend/ExtensionChromeTeams/README.md` |
| Maquette | `maquette/ecrans/teams.js`, `maquette/ecrans/teams-photos.js` |
| Décisions | 0069, 0186, 0189, 0191, 0199, 0207, 0246, 0258, 0300, 0305, 0306, 0307, 0308 |

## Les règles à ne pas casser

- **Ton message part sous ton geste, sans accord** (ADR 0189) : par l'extension du compte, sous le nom de qui y est
  connecté dans Teams.
- **Ta réponse dans une discussion rend sans objet celle qu'elle y avait préparée** (ADR 0199) : refusée
  (« Répondu autrement »), et sa carte le dit.
- **Sur un compte qu'on te partage**, les messages de son propriétaire sont à gauche, à son nom ; « Toi » ne se dit
  que sur un compte à toi.
- **Une photo de profil ne vient que de l'API** (ADR 0300) : `api/teams.ts::teamsPhotoUrl` ne charge que l'adresse
  qu'elle donne. Sans photo, les initiales ; un groupe garde son carré.
- **« Citer » n'existe que là où le serveur cite** (ADR 0305) : un tête-à-tête ou un groupe où tu peux écrire, ni
  canal ni réunion.
- **Un compte qui n'est plus à toi** ferme son fil ouvert et ramène à la liste, sans « Introuvable ».

## Les discussions et le fil

- La liste : un tête-à-tête porte le nom et la photo de l'autre personne, comme dans Teams.
- Le fil : tes messages à droite, les mentions, les images (ADR 0258) ; sous un message, ses réactions (son emoji, son
  compte, la tienne en couleur, qui a réagi au survol).
- « Citer » au survol d'un message (au doigt, en le touchant) : sa carte au-dessus du champ, et ton message part avec
  `reply_to`. Une réponse citée montre sa carte, qui mène au message cité s'il est chargé.
- **« Préremplir avec Mika »** (ADR 0306, 0308) : où elle en est se suit sur une ligne au-dessus du champ, relue par
  `GET …/teams/work` à chaque étape poussée, sans redessiner le champ. **« Corriger »** (ADR 0307) : le même que dans
  Mail.

## Ses réponses

- En carte dans la discussion, et dans « Ses brouillons » ; `#teams/brouillons/<id>` y surligne une réponse.
- La décider, la retoucher ; une réponse à un message : « Lui demander de la reprendre ». « Comment ça part » relit
  tes droits par `api/rights.ts`, la lecture que Paramètres et Outils partagent.

## Les réglages (Paramètres › Teams, `settings.ts`)

- Ses comptes Teams : leur voix (comment Mika y écrit à sa place), comment part ce qu'elle y prépare (ADR 0207, les
  pièces de `shared/sendrules.ts` que la fiche d'une boîte reprend), les retirer.
- La clé de leur extension (ADR 0069, 0186), montrée une seule fois ; l'extension même à télécharger, telle que le
  serveur l'a (ADR 0246). Un compte qu'on te partage se montre en lecture.
