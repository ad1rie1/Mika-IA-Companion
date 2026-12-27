# L'écran Paramètres : ce que tu règles pour toi

Ton compte, tes boîtes, tes comptes Teams, tes agendas, tes téléphones, ton navigateur, tes partages, tes services MCP et tes
serveurs. Paramètres est un cadre : il montre les pages de réglages que chaque écran de domaine écrit chez lui, et n'en a que deux à lui,
Compte et Partages. Dans la barre du bas d'un téléphone, il se dit « Réglages ».

| | |
|---|---|
| Code | `src/screens/parametres/` : `index.ts` (la liste des pages `PAGES`, les routes et routes d'action, les gestes délégués, les sous-onglets, la barre d'enregistrement), `account.ts` (Compte), `shares.ts` (Partages) |
| Les pages des domaines | `screens/mail/settings.ts` (Comptes mail), `screens/teams/settings.ts` (Teams), `screens/agenda/settings.ts` (Agendas), `screens/telephone/settings.ts` (Téléphones), `screens/navigateur/settings.ts` (Navigateur : un domaine sans écran à lui), `screens/outils/settings.ts` (Services MCP), `screens/serveurs/settings.ts` (Serveurs) |
| Le kit | `shared/settings.ts` (lignes, champs, sections, sous-onglets, lire un formulaire, un refus sous ses champs, `SaveBar`, `Page`, `Host`) ; `shared/sendrules.ts`, `shared/sharing.ts`, `shared/levels.ts` |
| API | `src/api/settings.ts`, `src/api/shares.ts`, et l'API de chaque domaine |
| Protocole | `backend/docs/protocole-moi/parametres.md` (§ 7), `backend/docs/protocole-moi/partages.md` (§ 9), `backend/docs/protocole-moi/services-mcp.md` (§ 8), `backend/docs/protocole-moi/telephone.md` (§ 5), `backend/docs/protocole-moi/navigateur.md` (§ 18) |
| Maquette | `maquette/ecrans/parametres.js` |
| Décisions | 0187, 0188, 0197, 0207, 0308, 0402 |

## Les règles à ne pas casser

- **Aucun écran de domaine n'importe rien de `screens/parametres/`**, tests compris (`tools/layers.test.ts`) : ce
  qu'il y prendrait vit dans `shared/`.
- **Une page de réglages s'écrit dans l'écran de son domaine** (`screens/<domaine>/settings.ts`), se dessine avec le
  kit de `shared/settings.ts` et s'inscrit dans `PAGES` (`index.ts`).
- **Une saisie pas encore enregistrée ne saute pas** : le direct relit la page ouverte (`settings`, `me`,
  `phone.phones`, `mail`, `teams`, `agenda`, `serveurs`, `coffre`, `navigateur`), une fois par trame (`onAny`), sauf sous une
  saisie ; de même après un geste.
- **Seul le propriétaire partage**, et seulement avec une personne qui a un compte (ADR 0188) ; ce qu'on te partage se
  montre en lecture.
- **Changer son mot de passe ferme toutes ses sessions** : la page se recharge, on se reconnecte.
- **Sur un téléphone, les boutons de la tête d'une section ou d'une fenêtre gardent leur libellé** ; seuls ceux de la
  barre de titre se réduisent à leur icône.

## Les onglets

- `#parametres/<onglet>` : Compte, Comptes mail, Teams, Agendas, Téléphones, Navigateur, Partages, Services MCP,
  Serveurs. Ce que fait chaque page de domaine est dans la fiche de son écran : `docs/mail.md`, `docs/teams.md`,
  `docs/agenda.md`, `docs/telephone.md`, `docs/outils.md`, `docs/serveurs.md`.
- **Navigateur** (`screens/navigateur/settings.ts`, ADR 0402) : si ton Chrome est branché, où Mika peut y aller (tous
  les sites, ou une liste), ce qui l'arrête, la clé de l'extension (montrée une fois), l'extension à télécharger.
- **Une route d'action** ouvre la fenêtre qu'un bouton promet, depuis un autre écran ou la palette :
  `#parametres/mcp/+brancher`, `#parametres/compte/+mot-de-passe`, `#parametres/partages/+partager`,
  `#parametres/serveurs/+generer`. L'adresse
  redevient ensuite celle de l'onglet.

## Compte (`account.ts`)

- Ton nom (celui sous lequel Mika te connaît), ton identifiant, ton rôle ; « Lui demander » ouvre le chat avec
  « Qu'est-ce que tu sais de moi ? » posé dans le champ (`shared/ask.ts`).
- Ton mot de passe ; le thème de ce navigateur (Système, Clair, Sombre).

## Partages (`shares.ts`, ADR 0188)

- Ce que tu partages (tes boîtes, tes comptes Teams, tes services, tes agendas, tes entrées du coffre, tes machines),
  avec qui et à quel niveau : lire ; lire et préparer ; s'en servir — utiliser, modifier pour le coffre ; se
  connecter, administrer pour une machine (`shared/levels.ts` dit ce qu'ouvre chaque niveau). Une entrée ou une
  machine s'ouvre où elle se partage (le Coffre, la fiche › Accès).
- Ce qu'on te partage ; « Partager… », la fenêtre de `shared/sharing.ts`.
